/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/components/OperationalSettingsCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-30T23:45:00Z (UTC)
 * VERSÃO: v5.50.0
 * PROPÓSITO: Card de configurações operacionais no Cloud Firestore: Nome Amigável da
 *            Estação, Meta de Umidade do Solo (0..100%) e Tempo de Rega Manual (1..15m).
 * CHANGELOG:
 * - v5.73.0 (UX-06): "Tempo padrão da rega manual" em SEGUNDOS (10–60 s de 1 em 1, depois de 30 em 30 s),
 *   o mesmo para o botão do site e o da caixa. Ao salvar grava os segundos e os minutos antigos no
 *   Firestore e, com a estação online, ajusta o botão da caixa (`btn_irrig_min`, minutos inteiros
 *   até o firmware 5.33.0) e espera a confirmação.
 * - v5.50.0: o FUSO saiu daqui e foi para o cartão "Localização da estação", que salva
 *            cidade, coordenadas e fuso juntos. Este cartão NÃO grava mais
 *            `timezone_offset` (antes podia regravar um fuso antigo por cima do novo).
 * - v5.25.0: [Auditorias 04 e 05]
 *            1. Suporte à prop `disabled` para desabilitar controles nativos no modo
 *               Recrutador (`isDemoUser`), impedindo navegação/submissão via teclado;
 *            2. Preserva valores de `targetMoisture` e `timezoneOffset` fora dos
 *               presets padrão.
 * =====================================================================================
 */

import React, { useEffect, useState } from 'react';
import {
  Sprout,
  Save,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Tag,
} from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { DeviceModel } from '../../devices/model/device.types';
import { updateDeviceOperationalSettings } from '../../devices/api/deviceRepository';
import {
  generateClientCommandId,
  sendLocalControlsConfigCommand,
  waitForCommandAck,
} from '../../irrigation/api/commandApi';
import { useLatestTelemetry } from '../../telemetry/hooks/useLatestTelemetry';
import { ManualDurationPicker } from '../../irrigation/components/ManualDurationPicker';
import {
  MANUAL_DEFAULT_ANCHOR_ID,
  MANUAL_DEFAULT_INPUT_ID,
  formatManualDuration,
  wholeMinutesFor,
} from '../../irrigation/model/manualDuration';
import { userFacingError } from '../../../shared/lib/userFacingError';

import { isOperationalDraftDirty, useReportUnsaved } from '../model/unsavedChanges';
interface OperationalSettingsCardProps {
  device: DeviceModel;
  disabled?: boolean;
}

export function OperationalSettingsCard({
  device,
  disabled = false,
}: OperationalSettingsCardProps) {
  const [deviceName, setDeviceName] = useState(device.settings.deviceName);
  const [targetMoisture, setTargetMoisture] = useState(device.settings.targetMoisture);
  const [manualSeconds, setManualSeconds] = useState(device.settings.manualDurationS);
  // v5.73.0: o botão da caixa segue o mesmo tempo (a estação informa o valor dela na telemetria)
  const queryClient = useQueryClient();
  const { data: telemetry } = useLatestTelemetry(device.id);
  const stationBtnMin = telemetry?.localControls?.btnIrrigMin ?? null;

  const [isSaving, setIsSaving] = useState(false);
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'warning' | 'error';
    message: string;
  } | null>(null);

  useEffect(() => {
    setDeviceName(device.settings.deviceName);
    setTargetMoisture(device.settings.targetMoisture);
    setManualSeconds(device.settings.manualDurationS);
    setFeedback(null);
  }, [
    device.id,
    device.settings.deviceName,
    device.settings.targetMoisture,
    device.settings.manualDurationS,
  ]);

  // v5.89.0 (WEB-DRAFT-01): avisa a página quando há alteração não salva nesta aba
  useReportUnsaved('rega', !disabled && isOperationalDraftDirty({ deviceName, targetMoisture, manualSeconds }, device.settings));

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (disabled) return;
    setFeedback(null);

    if (!deviceName.trim()) {
      setFeedback({ type: 'error', message: 'Informe um nome válido para a estação.' });
      return;
    }

    const originDeviceId = device.id;
    setIsSaving(true);
    try {
      await updateDeviceOperationalSettings(originDeviceId, {
        deviceName: deviceName.trim(),
        targetMoisture,
        manualDurationS: manualSeconds,
        manualDuration: wholeMinutesFor(manualSeconds),
      });
      const btnMin = wholeMinutesFor(manualSeconds);
      const note = manualSeconds % 60 !== 0 ? ' (a caixa ainda só aceita minutos inteiros)' : '';
      if (stationBtnMin === null) {
        setFeedback({ type: 'success', message: 'Salvo.' });
      } else if (stationBtnMin === btnMin) {
        setFeedback({ type: 'success', message: `Salvo. O botão da caixa já rega por ${btnMin} min${note}.` });
      } else if (!device.isOnline) {
        setFeedback({
          type: 'warning',
          message: `Salvo no site. A estação está offline: salve de novo quando ela voltar para o botão da caixa passar a ${btnMin} min.`,
        });
      } else {
        // O site já salvou: uma falha daqui em diante vira aviso, não erro.
        const ack = await sendLocalControlsConfigCommand({
          deviceId: originDeviceId,
          btnIrrigMin: btnMin,
          commandId: generateClientCommandId('cfg'),
        })
          .then((res) =>
            waitForCommandAck({
              deviceId: originDeviceId,
              commandId: res.commandId,
              targetStatuses: ['done', 'failed', 'error', 'publish_failed'],
              expectedAction: 'config',
              timeoutMs: 15_000,
            }),
          )
          .catch(() => null);
        if (ack && ack.status === 'done' && ack.result !== 'failed') {
          setFeedback({ type: 'success', message: `Salvo. O botão da caixa agora rega por ${btnMin} min${note}.` });
          void queryClient.invalidateQueries({ queryKey: ['telemetry', 'latest'] });
        } else {
          setFeedback({
            type: 'warning',
            message: 'Salvo no site, mas a estação não confirmou o ajuste do botão da caixa. Tente salvar de novo.',
          });
        }
      }
    } catch (err: unknown) {
      setFeedback({
        type: 'error',
        message: userFacingError(err, 'Falha ao salvar configurações.'),
      });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="bg-surface rounded-2xl border border-line p-6 shadow-sm">
      <div className="flex items-center gap-3 border-b border-line pb-4 mb-5">
        <div className="p-2.5 rounded-xl bg-brand-soft/60 text-brand-strong">
          <Sprout className="w-5 h-5" />
        </div>
        <div>
          <h2 className="text-base font-extrabold text-ink">
            Rega
          </h2>
          <p className="text-xs text-ink-muted">
            Valem para a rega manual e para as agendas
          </p>
        </div>
      </div>

      <form onSubmit={handleSave} className="space-y-5">
        <div className="max-w-xl">
          {/* Nome da Estação */}
          <div>
            <label
              htmlFor="op-device-name"
              className="block text-xs font-bold text-ink mb-1.5"
            >
              Nome da estação
            </label>
            <div className="relative">
              <Tag className="w-4 h-4 text-ink-muted absolute left-3.5 top-3" />
              <input
                id="op-device-name"
                type="text"
                disabled={disabled || isSaving}
                maxLength={60}
                value={deviceName}
                onChange={(e) => setDeviceName(e.target.value)}
                className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-line text-sm font-semibold focus:outline-none focus:border-brand disabled:bg-slate-100"
              />
            </div>
          </div>
        </div>

        {/* Sliders de Meta de Umidade e Duração Manual */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="p-4 rounded-xl bg-sunken/60 border border-line space-y-2">
            <div className="flex items-center justify-between">
              <label
                htmlFor="op-target-moisture"
                className="text-xs font-bold text-ink"
              >
                Meta de Umidade do Solo
              </label>
              <span className="px-2.5 py-0.5 rounded-full bg-brand-soft text-brand-strong text-xs font-extrabold">
                {targetMoisture}%
              </span>
            </div>
            <p className="text-xs text-ink-muted">
              Agendamentos são ignorados automaticamente se o solo já estiver ≥ {targetMoisture}%.
            </p>
            <input
              id="op-target-moisture"
              type="range"
              disabled={disabled || isSaving}
              min={0}
              max={100}
              step={1}
              value={targetMoisture}
              onChange={(e) => setTargetMoisture(Number(e.target.value))}
              className="w-full accent-[#2E7D32] cursor-pointer"
            />
          </div>

          {/* v5.73.0 (UX-06): um tempo só para o botão do site e o da caixa, em segundos */}
          {/* v5.74.1 (UX-12): âncora do link "mudar em Configurações" da tela inicial */}
          <div
            id={MANUAL_DEFAULT_ANCHOR_ID}
            className="p-4 rounded-xl bg-sunken/60 border border-line space-y-2 scroll-mt-40"
            data-testid="manual-duration-default"
          >
            <ManualDurationPicker
              id={MANUAL_DEFAULT_INPUT_ID}
              label="Tempo padrão da rega manual"
              valueSeconds={manualSeconds}
              onChange={setManualSeconds}
              isDemoUser={false}
              disabled={disabled || isSaving}
            />
            <p className="text-xs text-ink-muted">
              Vale para o botão de rega do site e para o botão da caixa (segurar 1 s).
              {stationBtnMin !== null && (
                <> Hoje a caixa rega por {stationBtnMin} min{manualSeconds % 60 !== 0 ? `; com ${formatManualDuration(manualSeconds)} ela usará ${wholeMinutesFor(manualSeconds)} min, porque ainda só aceita minutos inteiros` : ''}.</>
              )}
            </p>
          </div>
        </div>

        {feedback && (
          <div
            role="status"
            aria-live="polite"
            className={`p-3.5 rounded-xl border flex items-center gap-2.5 text-xs font-semibold ${
              feedback.type === 'success'
                ? 'bg-emerald-50 border-emerald-200 text-brand'
                : feedback.type === 'warning'
                  ? 'bg-amber-50 border-amber-200 text-warning'
                  : 'bg-red-50 border-red-200 text-danger'
            }`}
          >
            {feedback.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.message}</span>
          </div>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={disabled || isSaving}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-brand hover:bg-brand-strong text-white text-xs font-extrabold shadow-sm transition disabled:opacity-50"
          >
            {isSaving ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Save className="w-4 h-4" />
            )}
            <span>Salvar parâmetros</span>
          </button>
        </div>
      </form>
    </div>
  );
}