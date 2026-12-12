/**
 * web 5.81.3 — manutenção pedida pela auditoria externa do site 5.81.2 (12/12/2026).
 *
 * WEB-NOW-UNCERT-01 (F01, Alta, válvula): o topo do Monitor ("Agora na estação") lia só o Firestore
 * e podia dizer "Tudo certo / Fechada" enquanto o card da irrigação dizia "Estado não confirmado".
 * Agora os dois leem o mesmo estado do comando (`valveCommandStatus.ts`).
 * E2E-FAKE-SNAP-01 (F03): o Firebase falso do Playwright não entendia `onSnapshot(ref, opções, next)`.
 * WEB-STOP-OFFLINE-01 (F04, só o texto): offline com rega aberta ou em dúvida, dizer o que fazer.
 * WEB-NAV-OTA-01: o aviso "Atualizar para vX" abre a aba Firmware.
 * Relatório: docs/auditorias/2026-12-12-revisao-auditoria-externa-web-5812.md (privado).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { assessStationNow, type StationNowInput } from '../features/monitor/model/stationNow';
import {
  getValveCommandStatus,
  readUncertainty,
  resetValveCommandStatusForTests,
  setValveCommandBusy,
  storeUncertainty,
  subscribeValveCommandStatus,
} from '../features/irrigation/model/valveCommandStatus';
import { resolveValveStatusLine } from '../features/irrigation/components/valveControlView';
import { settingsHref } from '../features/station-settings/model/settingsTabs';
import { parseSnapshotArgs } from '../../e2e/fakes/snapshotArgs';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

const base: StationNowInput = {
  isOnline: true,
  freshness: 'fresh',
  hasTelemetry: true,
  soilMoisture: 40,
  soilFault: false,
  rainDetected: false,
  targetMoisture: 55,
  valveOpen: false,
  valvePending: false,
  valveEndsAt: null,
  otaInProgress: false,
  enableWeatherControl: true,
  nextRun: null,
  nowMs: Date.UTC(2026, 11, 12, 10, 21, 0),
  tzOffset: -3,
};
const idle = { busyAction: null, uncertain: false } as const;
const POSITIVOS = /Tudo certo|Fechada|Desligada/;

afterEach(() => resetValveCommandStatusForTests());

describe('WEB-NOW-UNCERT-01 topo do Monitor com o mesmo estado do comando (os 6 estados da auditoria)', () => {
  it('WEB-5813-01 enviando o pedido de rega: "Aguardando a estação", nunca "Tudo certo"', () => {
    const v = assessStationNow({ ...base, command: { busyAction: 'on', uncertain: true } });
    expect(v.level).toBe('attention');
    expect(v.headline).toBe('Aguardando a estação');
    expect(v.detail).toMatch(/Pedido de rega enviado/);
    expect(v.valve).toMatchObject({ title: 'Iniciando', chip: 'Enviando' });
    expect(`${v.headline} ${v.valve.title}`).not.toMatch(POSITIVOS);
  });

  it('WEB-5813-02 parada a caminho com a válvula aberta: "Parando", não "Regando agora"', () => {
    const v = assessStationNow({ ...base, valveOpen: true, command: { busyAction: 'off', uncertain: true } });
    expect(v.headline).toBe('Aguardando a estação');
    expect(v.detail).toMatch(/Pedido de parada enviado/);
    expect(v.valve.title).toBe('Parando');
  });

  it('WEB-5813-03 prazo vencido sem resposta (caso F01): topo em dúvida, nunca "Tudo certo / Fechada"', () => {
    const v = assessStationNow({ ...base, command: { busyAction: null, uncertain: true } });
    expect(v.level).toBe('attention');
    expect(v.headline).toBe('Estado da válvula não confirmado');
    expect(v.detail).toMatch(/Enviar parada de segurança/);
    expect(v.valve).toMatchObject({ title: 'Não confirmado', chip: 'Incerta' });
    expect(v.valve.detail).toMatch(/pode estar aberta \(último dado: fechada\)/);
    expect(`${v.headline} ${v.valve.title}`).not.toMatch(POSITIVOS);
  });

  it('WEB-5813-04 parada sem resposta com o último dado "aberta": dúvida, não "Regando agora"', () => {
    const v = assessStationNow({ ...base, valveOpen: true, command: { busyAction: null, uncertain: true } });
    expect(v.headline).toBe('Estado da válvula não confirmado');
    expect(v.valve.detail).toMatch(/último dado: aberta/);
  });

  it('WEB-5813-05 confirmação de abertura (sem dúvida): "Regando agora" como antes', () => {
    const v = assessStationNow({ ...base, valveOpen: true, command: idle });
    expect(v.headline).toBe('Regando agora');
    expect(v.valve.title).toBe('Regando');
  });

  it('WEB-5813-06 confirmação de parada (sem dúvida): "Tudo certo / Fechada" só aqui', () => {
    const v = assessStationNow({ ...base, command: idle });
    expect(v.headline).toBe('Tudo certo');
    expect(v.valve.title).toBe('Fechada');
  });

  it('WEB-5813-07 sem contato e comando em dúvida: "Estação offline" com a orientação de conferir no local', () => {
    const v = assessStationNow({ ...base, isOnline: false, command: { busyAction: null, uncertain: true } });
    expect(v.level).toBe('problem');
    expect(v.headline).toBe('Estação offline');
    expect(v.detail).toMatch(/último comando não foi confirmado.*Confira no local/);
    expect(v.valve.title).toBe('Não confirmado');
  });

  it('WEB-5813-08 sem o campo novo, tudo igual à 5.81.2 (cartões antigos e testes antigos)', () => {
    const v = assessStationNow(base);
    expect(v.headline).toBe('Tudo certo');
    expect(v.valve).toEqual({ title: 'Fechada', detail: 'nenhuma rega em andamento' });
    expect(assessStationNow({ ...base, isOnline: false }).detail).toBe('Sem conexão com a nuvem: as regas agendadas não chegam até ela.');
  });
});

describe('WEB-NOW-UNCERT-01 estado do comando compartilhado (valveCommandStatus)', () => {
  it('WEB-5813-09 marca "sem confirmação" e comando a caminho avisam quem escuta, com foto estável', () => {
    const calls = vi.fn();
    const off = subscribeValveCommandStatus(calls);
    const a = getValveCommandStatus('D1');
    expect(a).toEqual({ busyAction: null, uncertain: false });
    expect(getValveCommandStatus('D1')).toBe(a); // mesma foto enquanto nada muda

    setValveCommandBusy('D1', 'on');
    expect(getValveCommandStatus('D1')).toEqual({ busyAction: 'on', uncertain: false });
    setValveCommandBusy('D1', 'on'); // repetido: não avisa de novo
    storeUncertainty('D1', true);
    expect(readUncertainty('D1')).toBe(true);
    setValveCommandBusy('D1', null);
    expect(getValveCommandStatus('D1')).toEqual({ busyAction: null, uncertain: true });
    expect(getValveCommandStatus('D2')).toEqual({ busyAction: null, uncertain: false }); // outra estação
    storeUncertainty('D1', false);
    expect(getValveCommandStatus('D1').uncertain).toBe(false);
    expect(calls).toHaveBeenCalledTimes(4);
    off();
    storeUncertainty('D1', true);
    expect(calls).toHaveBeenCalledTimes(4);
  });

  it('WEB-5813-10 sem estação escolhida: nada em dúvida', () => {
    expect(getValveCommandStatus(null)).toEqual({ busyAction: null, uncertain: false });
  });

  it('WEB-5813-11 o topo lê o estado publicado e NÃO chama o hook de comando (evita ouvinte e envio duplicados)', () => {
    const card = semComentarios(src('features/monitor/components/StationNowCard.tsx'));
    expect(card).toContain('useValveCommandStatus(device.id)');
    expect(card).toMatch(/assessStationNow\(\{[\s\S]*command,/);
    expect(card).not.toContain('useValveControl');
    expect(card).toContain('href="#controle-irrigacao"');
    expect(src('pages/MonitorPage.tsx')).toContain('id="controle-irrigacao"');
  });

  it('WEB-5813-12 o hook publica o comando a caminho e usa a MESMA marca (sem cópia local)', () => {
    const hook = semComentarios(src('features/irrigation/hooks/useValveControl.ts'));
    expect(hook).toContain("from '../model/valveCommandStatus'");
    expect(hook).toMatch(/setValveCommandBusy\(device\.id, phase !== 'idle'/);
    expect(hook).toMatch(/return \(\) => setValveCommandBusy\(id, null\)/);
    expect(hook).not.toContain('uncertainDevices');
    expect(hook).not.toContain('agro:valve-unconfirmed');
  });
});

describe('WEB-STOP-OFFLINE-01 (texto) card da irrigação offline', () => {
  const offline = { isBusy: false, isOnline: false, otaActive: false, feedback: null, lastConfirmation: null };
  it('WEB-5813-13 offline com rega aberta ou em dúvida: diz que a parada não sai e o que fazer no local', () => {
    for (const extra of [{ isValveOpen: true, confirmationUncertain: false }, { isValveOpen: false, confirmationUncertain: true }]) {
      const s = resolveValveStatusLine({ ...offline, ...extra });
      expect(s.tone).toBe('error');
      expect(s.text).toMatch(/a parada não pode ser enviada nem confirmada agora\. Se a água estiver correndo, feche o registro no local\./);
    }
  });
  it('WEB-5813-14 offline sem rega nem dúvida: frase de antes', () => {
    expect(resolveValveStatusLine({ ...offline, confirmationUncertain: false }).text).toBe(
      'Estação offline. O acionamento remoto fica bloqueado por segurança.',
    );
  });
});

describe('WEB-NAV-OTA-01 aviso de atualização abre a aba Firmware', () => {
  it('WEB-5813-15 botão do topo e item "Configurações" do celular com selo usam a aba Firmware', () => {
    expect(settingsHref('firmware')).toBe('/settings?aba=firmware');
    const shell = semComentarios(src('app/layouts/AppShell.tsx'));
    expect(shell).toMatch(/to=\{settingsHref\('firmware'\)\}[\s\S]{0,600}Atualizar para v/);
    const more = semComentarios(src('app/layouts/MobileMoreSheet.tsx'));
    expect(more).toContain("to === '/settings' && otaBadge ? settingsHref('firmware') : to");
  });
});

describe('E2E-FAKE-SNAP-01 o Firebase falso do Playwright entende as formas de onSnapshot', () => {
  const next = () => undefined;
  const error = () => undefined;
  it('WEB-5813-16 (next, error), ({next, error}), (opções, next, error) e (opções, {next, error})', () => {
    expect(parseSnapshotArgs(next, error)).toEqual({ next, error });
    expect(parseSnapshotArgs({ next, error })).toEqual({ next, error });
    // A forma da confirmação do comando (commandApi.ts): era a que o falso não entendia.
    expect(parseSnapshotArgs({ includeMetadataChanges: true }, next, error)).toEqual({ next, error });
    expect(parseSnapshotArgs({ includeMetadataChanges: true }, { next, error })).toEqual({ next, error });
    expect(parseSnapshotArgs({ includeMetadataChanges: true }, next)).toEqual({ next, error: undefined });
  });
  it('WEB-5813-17 forma desconhecida não vira ouvinte mudo: devolve null (o falso registra o erro)', () => {
    expect(parseSnapshotArgs({ includeMetadataChanges: true })).toBeNull();
    expect(parseSnapshotArgs(undefined)).toBeNull();
    const fake = src('../e2e/fakes/firebase-firestore.ts');
    expect(fake).toContain('fakeErrors');
    expect(fake).not.toMatch(/catch \(e\) \{\s*console\.error\(e\);/);
  });
  it('WEB-5813-18 o site usa mesmo a forma com opções (o teste do falso cobre o caminho real)', () => {
    expect(src('features/irrigation/api/commandApi.ts')).toMatch(/onSnapshot\(\s*cmdRef,\s*\{ includeMetadataChanges: true \},/);
  });
});
