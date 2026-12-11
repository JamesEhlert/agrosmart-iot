/**
 * Testes da 5.70.0 (WEB-VALVE-01): confirmação antes de regar à mão com o solo na meta ou acima,
 * ou com chuva detectada. Cenário real de 11/12/2026 (01:08Z): o titular ligou a válvula pelo site
 * com o solo em 91% e a meta em 52%; a agenda das 00:20Z tinha sido pulada por
 * "Solo já húmido em 86% (Meta: 52%)".
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { manualStartAdvice, type ManualStartContext } from '../features/irrigation/model/manualStartAdvice';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

const AGORA = Date.UTC(2026, 11, 11, 1, 8, 0);
/** Leitura de 10 s atrás, solo em 91%, meta 52%, sem chuva. */
function ctx(over: Partial<ManualStartContext> = {}): ManualStartContext {
  return {
    soilMoisture: 91,
    soilFault: false,
    rainDetected: false,
    readingMs: AGORA - 10_000,
    nowMs: AGORA,
    intervalMs: 30_000,
    targetMoisture: 52,
    ...over,
  };
}

describe('WEB-VALVE-01 — quando perguntar antes de regar à mão', () => {
  it('WEB-570-01 solo acima da meta: pergunta e mostra os dois números', () => {
    const a = manualStartAdvice(ctx());
    expect(a).not.toBeNull();
    expect(a!.reasons).toEqual(['wet_soil']);
    expect(a!.title).toBe('O solo já está úmido');
    expect(a!.message).toContain('91% (meta 52%)');
    expect(a!.message).toContain('Quer regar mesmo assim?');
    expect(a!.confirmLabel).toBe('Regar mesmo assim');
    expect(a!.cancelLabel).toBe('Não regar');
    expect(a!.soilPct).toBe(91);
    expect(a!.targetPct).toBe(52);
  });

  it('WEB-570-02 solo exatamente na meta: pergunta (mesma comparação da agenda, >=)', () => {
    expect(manualStartAdvice(ctx({ soilMoisture: 52 }))!.reasons).toEqual(['wet_soil']);
  });

  it('WEB-570-03 solo abaixo da meta e sem chuva: rega sem pergunta', () => {
    expect(manualStartAdvice(ctx({ soilMoisture: 51.9 }))).toBeNull();
    expect(manualStartAdvice(ctx({ soilMoisture: 0 }))).toBeNull();
  });

  it('WEB-570-04 chuva detectada com solo seco: pergunta só pela chuva', () => {
    const a = manualStartAdvice(ctx({ soilMoisture: 20, rainDetected: true }));
    expect(a!.reasons).toEqual(['rain']);
    expect(a!.title).toBe('Está chovendo na estação');
    expect(a!.message).not.toContain('meta');
    expect(a!.soilPct).toBeNull();
    expect(a!.targetPct).toBeNull();
  });

  it('WEB-570-05 chuva e solo úmido: um aviso só, com os dois motivos', () => {
    const a = manualStartAdvice(ctx({ rainDetected: true }));
    expect(a!.reasons).toEqual(['wet_soil', 'rain']);
    expect(a!.message).toContain('chuva');
    expect(a!.message).toContain('91% (meta 52%)');
  });

  it('WEB-570-06 sensor de solo em falha: o site não afirma que o solo está úmido', () => {
    expect(manualStartAdvice(ctx({ soilFault: true, soilMoisture: 100 }))).toBeNull();
    // com falha no solo, a chuva continua valendo
    expect(manualStartAdvice(ctx({ soilFault: true, rainDetected: true }))!.reasons).toEqual(['rain']);
  });

  it('WEB-570-07 leitura antiga ou ausente: sem pergunta (dado velho não decide)', () => {
    expect(manualStartAdvice(ctx({ readingMs: AGORA - 10 * 60_000 }))).toBeNull();
    expect(manualStartAdvice(ctx({ readingMs: AGORA - 10 * 60_000, rainDetected: true }))).toBeNull();
    expect(manualStartAdvice(ctx({ readingMs: null }))).toBeNull();
    expect(manualStartAdvice(ctx({ soilMoisture: null }))).toBeNull();
  });

  it('WEB-570-08 intervalo de coleta longo (30 min no jardim): a leitura de 40 min atrás ainda vale', () => {
    const a = manualStartAdvice(ctx({ readingMs: AGORA - 40 * 60_000, intervalMs: 30 * 60_000 }));
    expect(a!.reasons).toEqual(['wet_soil']);
    // sem o intervalo informado usa 30 s: a mesma leitura é velha
    expect(manualStartAdvice(ctx({ readingMs: AGORA - 40 * 60_000, intervalMs: null }))).toBeNull();
  });

  it('WEB-570-09 valores quebrados não derrubam a tela nem inventam aviso', () => {
    expect(manualStartAdvice(ctx({ soilMoisture: Number.NaN }))).toBeNull();
    expect(manualStartAdvice(ctx({ targetMoisture: Number.NaN }))).toBeNull();
    expect(manualStartAdvice(ctx({ soilMoisture: 91.6, targetMoisture: 51.5 }))!.message).toContain('92% (meta 52%)');
  });
});

describe('WEB-VALVE-01 — ligação no card da válvula', () => {
  const card = src('features/irrigation/components/ValveControlCard.tsx');
  const handler = card.slice(card.indexOf('const handleMainClick'), card.indexOf('const handleQuickMinutesChange'));

  it('WEB-570-10 PARAR nunca pergunta: sai antes de qualquer confirmação', () => {
    const stop = handler.indexOf('requestValveStop()');
    const ask = handler.indexOf('await confirm(');
    expect(stop).toBeGreaterThan(0);
    expect(ask).toBeGreaterThan(stop);
    expect(handler.slice(stop, ask)).toContain('return;');
  });

  it('WEB-570-11 INICIAR só envia depois do "sim" e com o botão ainda em "iniciar"', () => {
    expect((handler.match(/await confirm\(/g) ?? []).length).toBe(1);
    expect((handler.match(/triggerValveToggle\(selectedSeconds\)/g) ?? []).length).toBe(1);
    expect(handler.indexOf('if (!ok || !stillStartable) return;')).toBeGreaterThan(handler.indexOf('await confirm('));
    expect(handler.indexOf('triggerValveToggle(selectedSeconds)')).toBeGreaterThan(handler.indexOf('if (!ok || !stillStartable) return;'));
    expect(handler).toContain("viewRef.current.action === 'start'");
    expect(handler).toContain('deviceIdRef.current === askedDeviceId');
  });

  it('WEB-570-12 a escolha vai para o registro de diagnóstico, sem dado pessoal', () => {
    expect(handler).toContain("'ui.valve.start_advice'");
    expect(handler).toMatch(/decision: !ok \? 'cancelled'/);
    expect(handler).not.toMatch(/uid|email/i);
  });

  it('WEB-570-13 a página do monitor entrega o último pacote ao card', () => {
    expect(src('pages/MonitorPage.tsx')).toMatch(/<ValveControlCard\s+device=\{selectedDevice\}\s+telemetry=\{telemetry \?\? null\}/);
  });

  it('WEB-570-14 a regra é só interface: o envio do comando não mudou de lugar', () => {
    const rule = src('features/irrigation/model/manualStartAdvice.ts');
    expect(rule).not.toMatch(/fetch\(|sendValveCommand|firebase/i);
    expect(src('features/irrigation/hooks/useValveControl.ts')).not.toContain('manualStartAdvice');
  });

  it('WEB-570-15 versão 5.70.0 ou mais nova', () => {
    const [maj, min] = String(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).split('.').map(Number);
    expect(maj > 5 || (maj === 5 && min >= 70)).toBe(true);
  });
});
