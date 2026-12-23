/**
 * web 5.82.0 — manutenção antes da instalação no jardim (14/12/2026), itens do backlog do site.
 *
 * WEB-LATE-ACK-02 (F02): recarregar a aba retoma a ESCUTA da confirmação tardia (nunca reenvia).
 * WEB-OTA-VERIFIED-01: rodapé do OTA só diz "Verificado" quando é a própria versão alvo.
 * WEB-FW-SRC-01 (F11): a saúde diz de onde vem a versão do firmware e mostra as duas se divergirem.
 * WEB-DEMO-TTL-01 (F06): passe de convidado até 4 h (contrato) e recusa de duração sem nome de campo.
 * WEB-CAL-03 (F07), WEB-A11Y-01/02 (F08/F09): calibração a 320 px, setas com nome, cor da pressão.
 * Relatório: docs/auditorias/2026-12-12-revisao-auditoria-externa-web-5812.md (privado).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  clearPendingLateAck,
  lateAckOwner,
  loadPendingLateAck,
  savePendingLateAck,
  type PendingLateAck,
} from '../features/irrigation/model/lateAckResume';
import { otaFooterVersionText } from '../features/firmware-update/model/otaFooter';
import { firmwareTileText } from '../features/telemetry/components/StationHealthCard';
import {
  DEMO_PASS_MAX_MINUTES_CONTRACT,
  DURATION_PRESETS,
  demoPassDurationMessage,
} from '../features/station-settings/components/DemoAccessManagerCard';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');

class MemoryStorage {
  private m = new Map<string, string>();
  getItem(k: string) { return this.m.has(k) ? (this.m.get(k) as string) : null; }
  setItem(k: string, v: string) { this.m.set(k, String(v)); }
  removeItem(k: string) { this.m.delete(k); }
  clear() { this.m.clear(); }
  key(i: number) { return [...this.m.keys()][i] ?? null; }
  get length() { return this.m.size; }
}

const NOW = Date.UTC(2026, 11, 14, 23, 50, 0);
const OWNER = lateAckOwner('uid-titular-exemplo', null) as string;
const pending = (over: Partial<PendingLateAck> = {}): PendingLateAck => ({
  v: 1,
  deviceId: 'estacao-exemplo',
  commandId: 'app-1797000000000-000001',
  action: 'off',
  owner: OWNER,
  untilMs: NOW + 60 * 60_000,
  ...over,
});

describe('web 5.82.0 — escuta tardia sobrevive ao recarregar (WEB-LATE-ACK-02)', () => {
  const original = (globalThis as { sessionStorage?: unknown }).sessionStorage;
  beforeEach(() => {
    (globalThis as { sessionStorage?: unknown }).sessionStorage = new MemoryStorage();
  });
  afterEach(() => {
    (globalThis as { sessionStorage?: unknown }).sessionStorage = original;
  });

  it('WEB-582-01 guarda e devolve a escuta do mesmo dono e da mesma estação', () => {
    savePendingLateAck(pending());
    expect(loadPendingLateAck('estacao-exemplo', OWNER, NOW)).toEqual(pending());
  });

  it('WEB-582-02 outro dono (outra conta ou outro passe de convidado) não herda a escuta, e ela é apagada', () => {
    const convidadoA = lateAckOwner('uid-demo', 'sessao-a') as string;
    const convidadoB = lateAckOwner('uid-demo', 'sessao-b') as string;
    expect(convidadoA).not.toBe(convidadoB);
    savePendingLateAck(pending({ owner: convidadoA }));
    expect(loadPendingLateAck('estacao-exemplo', convidadoB, NOW)).toBeNull();
    expect(loadPendingLateAck('estacao-exemplo', convidadoA, NOW)).toBeNull();
  });

  it('WEB-582-03 login ainda carregando (sem dono) não decide nem apaga', () => {
    savePendingLateAck(pending());
    expect(lateAckOwner(null, null)).toBeNull();
    expect(loadPendingLateAck('estacao-exemplo', null, NOW)).toBeNull();
    expect(loadPendingLateAck('estacao-exemplo', OWNER, NOW)).not.toBeNull();
  });

  it('WEB-582-04 vencida, de outra estação ou malformada é descartada', () => {
    savePendingLateAck(pending({ untilMs: NOW - 1 }));
    expect(loadPendingLateAck('estacao-exemplo', OWNER, NOW)).toBeNull();
    savePendingLateAck(pending());
    expect(loadPendingLateAck('outra-estacao', OWNER, NOW)).toBeNull();
    globalThis.sessionStorage.setItem('agro:valve-late-ack:estacao-exemplo', '{"v":1,"action":"abrir"}');
    expect(loadPendingLateAck('estacao-exemplo', OWNER, NOW)).toBeNull();
    expect(globalThis.sessionStorage.getItem('agro:valve-late-ack:estacao-exemplo')).toBeNull();
    savePendingLateAck(pending());
    clearPendingLateAck('estacao-exemplo');
    expect(loadPendingLateAck('estacao-exemplo', OWNER, NOW)).toBeNull();
  });

  it('WEB-582-05 a retomada só escuta: nunca reenvia o pedido e respeita o prazo original', () => {
    const hook = src('features/irrigation/hooks/useValveControl.ts');
    const resume = hook.slice(hook.indexOf('// web 5.82.0 (WEB-LATE-ACK-02): ao abrir a tela'), hook.indexOf('// web 5.81.3 (WEB-NOW-UNCERT-01): o topo do Monitor'));
    expect(resume).toContain('loadPendingLateAck(device.id, lateOwner)');
    // web 5.87.0 (WEB-NAV-ACK-01): a retomada passa também de onde veio a escuta (saiu da tela ou prazo).
    expect(resume).toContain('startLateAckWatch(device.id, pending.commandId, pending.action, pending.untilMs, {');
    expect(resume).toContain('if (!readUncertainty(device.id))');
    expect(resume).not.toMatch(/sendValveCommand|triggerValveToggle|fetch\(/);
    const late = hook.slice(hook.indexOf('const startLateAckWatch'), hook.indexOf('const deviceValveOpen'));
    expect(late).toContain('timeoutMs: Math.max(1_000, untilMs - Date.now())');
    expect(late).toContain("logScope: 'ack.late'");
    expect(late).not.toContain('readValve');
  });

  it('WEB-582-06 um clique novo apaga a escuta guardada; a confirmação aplicada também', () => {
    const hook = src('features/irrigation/hooks/useValveControl.ts');
    const click = hook.slice(hook.indexOf('// web 5.81.2: um comando novo encerra a escuta'), hook.indexOf('abortControllerRef.current?.abort();\n    const controller'));
    expect(click).toContain('clearPendingLateAck(device.id);');
    const late = hook.slice(hook.indexOf('const startLateAckWatch'), hook.indexOf('const deviceValveOpen'));
    expect(late.indexOf('clearPendingLateAck(targetDeviceId);')).toBeLessThan(late.indexOf('resolveLateAck(ack, action,'));
  });
});

describe('web 5.82.0 — versões do firmware na tela', () => {
  it('WEB-582-07 durante o OTA o rodapé mostra a versão atual, nunca a última verificada de outra versão', () => {
    expect(otaFooterVersionText({ targetVersion: '5.33.2', verifiedFw: '5.33.1', currentFw: '5.33.0', inProgress: true }))
      .toBe('Alvo: v5.33.2 • Versão atual: v5.33.0');
    expect(otaFooterVersionText({ targetVersion: '5.33.2', verifiedFw: '5.33.1', currentFw: '5.33.0', inProgress: false }))
      .toBe('Alvo: v5.33.2 • Versão atual: v5.33.0');
    expect(otaFooterVersionText({ targetVersion: '5.33.2', verifiedFw: '5.33.2', currentFw: '5.33.2', inProgress: false }))
      .toBe('Alvo: v5.33.2 • Verificado: v5.33.2');
    expect(otaFooterVersionText({ targetVersion: 'v5.33.2', verifiedFw: null, currentFw: null, inProgress: true })).toBe('Alvo: v5.33.2');
    expect(src('features/firmware-update/components/OtaExecutivePanel.tsx')).not.toContain('` • Verificado: v${device.otaStatus.verifiedFw}`');
  });

  it('WEB-582-08 a saúde diz a fonte da versão e mostra as duas quando divergem', () => {
    expect(firmwareTileText('5.33.3', '5.33.3', 'app1')).toEqual({ v: 'v5.33.3', sub: 'partição app1 (última leitura)' });
    expect(firmwareTileText('5.33.2', '5.33.3', 'app0')).toEqual({ v: 'v5.33.2', sub: 'última leitura; a conexão informou v5.33.3' });
    expect(firmwareTileText(null, '5.33.3', null)).toEqual({ v: 'v5.33.3', sub: 'informada na conexão' });
    expect(firmwareTileText(null, null, null)).toEqual({ v: '--', sub: 'aguardando a estação informar' });
    expect(src('pages/MonitorPage.tsx')).toContain('connectionFw={selectedDevice.currentFw}');
    expect(src('features/firmware-update/components/OtaExecutivePanel.tsx')).not.toContain("'ainda não informada'");
  });
});

describe('web 5.82.0 — passe de convidado dentro do contrato (WEB-DEMO-TTL-01)', () => {
  it('WEB-582-09 a tela só oferece durações até o teto do contrato (RN-050: 240 min)', () => {
    expect(DEMO_PASS_MAX_MINUTES_CONTRACT).toBe(240);
    expect(Math.max(...DURATION_PRESETS.map((p) => p.minutes))).toBe(240);
    expect(DURATION_PRESETS.some((p) => p.minutes === 60)).toBe(true);
  });

  it('WEB-582-10 recusa por duração vira frase em português, sem o nome do campo', () => {
    const msg = demoPassDurationMessage('duration_minutes deve estar entre 5 e 240.');
    expect(msg).toBe('Neste ambiente o passe de convidado dura no máximo 4 horas. Escolha um tempo menor.');
    expect(msg).not.toContain('duration_minutes');
    expect(demoPassDurationMessage('duration_minutes deve estar entre 5 e 90.')).toContain('no máximo 90 minutos');
    expect(demoPassDurationMessage('Serviço temporariamente indisponível.')).toBeNull();
    expect(demoPassDurationMessage(null)).toBeNull();
  });
});

describe('web 5.82.0 — celular e acessibilidade (WEB-CAL-03, WEB-A11Y-01/02)', () => {
  it('WEB-582-11 calibração empilha em tela estreita e o botão tem contraste ≥ 4,5:1', () => {
    const card = src('features/station-settings/components/NvsCalibrationCard.tsx');
    expect(card).toContain('flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pt-2');
    expect(card).toContain('w-full sm:w-auto');
    expect(card).toContain('bg-amber-700 hover:bg-amber-800 text-white');
    expect(card).not.toContain('bg-[#F57C00] hover:bg-amber-700 text-white');
  });

  it('WEB-582-12 setas de paginação têm nome no celular; a pressão na tabela usa cor de texto com tema escuro', () => {
    for (const f of ['features/telemetry/components/TelemetryReadingsTable.tsx', 'features/events/components/EventsTimeline.tsx']) {
      const s = src(f);
      expect(s).toContain('aria-label="Página anterior"');
      expect(s).toContain('aria-label="Próxima página"');
    }
    const table = src('features/telemetry/components/TelemetryReadingsTable.tsx');
    expect(table).toContain('tabular-nums text-[#D81B60]');
    expect(src('app/styles/theme-dark.css')).toContain(':where(.dark) .text-\\[\\#D81B60\\]');
  });
});
