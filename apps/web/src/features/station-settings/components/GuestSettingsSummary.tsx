/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/components/GuestSettingsSummary.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * VERSÃO: v5.79.0 (UX-24)
 * PROPÓSITO: O que o convidado vê em Configurações: um resumo curto, só leitura, no lugar de
 *            dezenas de campos cinza desabilitados. Mostra só o que a projeção do convidado já
 *            traz (sem nome do local, sem coordenadas, sem dados do passe). A proteção de verdade
 *            continua no servidor e nas regras do Firestore; isto é só a tela.
 * =====================================================================================
 */

import { Link } from 'react-router-dom';
import { Lock } from 'lucide-react';
import type { DeviceModel } from '../../devices/model/device.types';
import { formatManualDuration, maxManualSeconds, resolveDefaultManualSeconds } from '../../irrigation/model/manualDuration';
import { formatOffset } from '../api/geocoding';
import { formatSendInterval } from '../model/settingsTabs';

export function GuestSettingsSummary({ device }: { device: DeviceModel }) {
  const s = device.settings;
  const rows: Array<{ k: string; v: string }> = [
    { k: 'Estação', v: s.deviceName || device.id },
    { k: 'Meta de umidade do solo', v: `${s.targetMoisture}%` },
    {
      k: 'Tempo padrão da rega manual',
      v: `${formatManualDuration(resolveDefaultManualSeconds(s.manualDurationS, s.manualDuration))} (seu limite: ${formatManualDuration(maxManualSeconds(true))} por rega)`,
    },
    { k: 'Envio de leituras', v: `a cada ${formatSendInterval(s.telemetryIntervalMs)}` },
    { k: 'Previsão de chuva nas agendas', v: s.enableWeatherControl ? 'ligada' : 'desligada' },
    { k: 'Fuso da estação', v: formatOffset(s.timezoneOffset) },
    { k: 'Firmware', v: device.currentFw ? `v${device.currentFw}` : 'ainda não informado' },
  ];

  return (
    <section className="bg-surface rounded-2xl border border-line p-5 shadow-sm space-y-4" data-testid="guest-settings-summary" aria-labelledby="guest-settings-title">
      <div className="flex items-start gap-3">
        <div className="p-2 rounded-xl bg-sunken text-ink-muted shrink-0" aria-hidden="true">
          <Lock className="w-5 h-5" />
        </div>
        <div>
          <h2 id="guest-settings-title" className="text-base font-extrabold text-ink">Como a estação está ajustada</h2>
          <p className="text-xs text-ink-muted mt-0.5 leading-relaxed">
            Só para leitura: os ajustes da estação ficam com o titular. Você pode ligar a válvula no{' '}
            <Link to="/monitor" className="font-bold text-brand hover:text-brand-strong">Monitoramento</Link> e criar as suas
            rotinas em <Link to="/schedules" className="font-bold text-brand hover:text-brand-strong">Agendamentos</Link>.
          </p>
        </div>
      </div>
      <dl className="divide-y divide-line rounded-xl border border-line overflow-hidden">
        {rows.map((r) => (
          <div key={r.k} className="px-4 py-2.5 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 bg-sunken/40">
            <dt className="text-xs font-semibold text-ink-muted">{r.k}</dt>
            <dd className="text-sm font-bold text-ink">{r.v}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
