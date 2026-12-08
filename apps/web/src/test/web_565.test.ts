/**
 * Web v5.65.0 — FW-BTN-2 / WEB-54: proteção do botão do display (firmware 5.30.4 + AckToFirestore v5.34.0).
 * Bancada 07/12/2026 22:10Z: ~110 apertos em 100 s viraram ~110 registros. Agora a estação troca a
 * tela no máximo a cada 0,4 s, pausa o botão por 30 s depois de 10 trocas em 1 min e manda UM registro
 * por rajada (`details.local_burst = {taps, span_s, ignored}`); a telemetria traz `disp_tap_ign` e
 * `disp_pause` (só quando > 0).
 */
import { describe, expect, it } from 'vitest';
import { parseStationLocalControls, parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import {
  describeDisplayButtonProtection,
  describeLocalControlsSummary,
} from '../features/telemetry/model/localControls';
import { describeLocalBurst } from '../features/events/model/auditPresentation';
import { GLOSSARY } from '../shared/glossary';

const BASE = { displayOn: true, displayDefaultOn: false, displayLeftS: 300, btnIrrigMin: 5, btnFault: 0, displayTapIgnored: 0, displayPauses: 0 };

describe('Web v5.65.0 — telemetria da proteção do botão do display', () => {
  it('WEB-565-01: lê disp_tap_ign e disp_pause', () => {
    const lc = parseStationLocalControls({ disp: 1, disp_def: 0, disp_left_s: 120, btn_min: 5, disp_tap_ign: 20, disp_pause: 2 });
    expect(lc?.displayTapIgnored).toBe(20);
    expect(lc?.displayPauses).toBe(2);
  });

  it('WEB-565-02: firmware até 5.30.3 (sem os campos) e valores estranhos valem 0', () => {
    const t = parseTelemetryItem({ timestamp: 1_796_700_000, sensors: {}, sys: { fw: '5.30.3', disp: 0, disp_def: 1 } });
    expect(t.localControls?.displayTapIgnored).toBe(0);
    expect(t.localControls?.displayPauses).toBe(0);
    const lc = parseStationLocalControls({ disp: 0, disp_tap_ign: -4, disp_pause: 'x' });
    expect(lc?.displayTapIgnored).toBe(0);
    expect(lc?.displayPauses).toBe(0);
  });

  it('WEB-565-03: resumo da saúde mostra pausas e ignorados, sem virar alerta', () => {
    expect(describeDisplayButtonProtection(BASE)).toBeNull();
    const s = describeLocalControlsSummary({ ...BASE, displayTapIgnored: 20, displayPauses: 1 });
    expect(s.tone).toBe('ok');
    expect(s.text).toContain('botão do display: 1 pausa anti-abuso, 20 apertos ignorados desde o último reinício');
    expect(describeDisplayButtonProtection({ ...BASE, displayTapIgnored: 1 })).toBe('botão do display: 1 aperto ignorado desde o último reinício');
    expect(describeDisplayButtonProtection({ ...BASE, displayPauses: 3, displayTapIgnored: 40 })).toContain('3 pausas anti-abuso, 40 apertos ignorados');
  });

  it('WEB-565-04: botão travado continua em atenção mesmo com contadores', () => {
    const s = describeLocalControlsSummary({ ...BASE, btnFault: 1, displayTapIgnored: 5 });
    expect(s.tone).toBe('warn');
    expect(s.text).toContain('5 apertos ignorados');
    expect(s.text).toContain('botão do display travado');
  });
});

describe('Web v5.65.0 — resumo da rajada na auditoria do evento', () => {
  it('WEB-565-05: rajada com ignorados', () => {
    expect(describeLocalBurst({ local_kind: 'disp', local_burst: { taps: 10, span_s: 4, ignored: 20 } }))
      .toBe('10 trocas da tela em 4 s · 20 apertos ignorados pela proteção');
  });

  it('WEB-565-06: uma troca só e menos de 1 s', () => {
    expect(describeLocalBurst({ local_burst: { taps: 1, span_s: 0, ignored: 0 } })).toBe('1 troca da tela em menos de 1 s');
    expect(describeLocalBurst({ local_burst: { taps: 2, span_s: 1, ignored: 1 } })).toBe('2 trocas da tela em 1 s · 1 aperto ignorado pela proteção');
  });

  it('WEB-565-07: sem resumo (firmware antigo) ou valores inválidos devolve null', () => {
    expect(describeLocalBurst(null)).toBeNull();
    expect(describeLocalBurst({ local_kind: 'disp' })).toBeNull();
    expect(describeLocalBurst({ local_burst: { taps: 0, span_s: 1 } })).toBeNull();
    expect(describeLocalBurst({ local_burst: { taps: '12', span_s: 1 } })).toBeNull();
    expect(describeLocalBurst({ local_burst: { taps: 3 } })).toBeNull();
    expect(describeLocalBurst({ local_burst: { taps: 2.5, span_s: 1 } })).toBeNull();
    expect(describeLocalBurst({ local_burst: 'x' })).toBeNull();
  });

  it('WEB-565-08: ignorados inválidos contam como 0 (o resto do resumo vale)', () => {
    expect(describeLocalBurst({ local_burst: { taps: 4, span_s: 2, ignored: -1 } })).toBe('4 trocas da tela em 2 s');
  });

  it('WEB-565-09: glossário explica que vários apertos viram um registro', () => {
    expect(GLOSSARY.eventoLocal.text).toContain('vários apertos seguidos viram um registro só');
  });
});
