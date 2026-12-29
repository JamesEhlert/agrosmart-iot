/**
 * =====================================================================================
 * ARQUIVO: src/pages/SettingsPage.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-11
 * VERSÃO: v5.79.0 (UX-19 abas; UX-24 resumo do convidado); v5.57.0; v5.25.1
 * PROPÓSITO: Configurações da estação em abas (Rega · Local e previsão · Sensor e display ·
 *            Firmware · Convidado). A aba fica na URL (`?aba=`). O convidado não vê abas nem
 *            campos desabilitados: vê um resumo só leitura (GuestSettingsSummary).
 * =====================================================================================
 */

import { useCallback, useRef, useState, type KeyboardEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Unlink, ShieldAlert, AlertCircle, Settings } from 'lucide-react';
import { PageHeader } from '../shared/ui';
import { cn } from '../shared/ui/cn';
import { useAuth } from '../features/auth/hooks/useAuth';
import { useSelectedDevice } from '../features/devices/hooks/useSelectedDevice';
import { unlinkDeviceFromCurrentUser } from '../features/devices/api/deviceRepository';
import { OperationalSettingsCard } from '../features/station-settings/components/OperationalSettingsCard';
import { StationLocationCard } from '../features/station-settings/components/StationLocationCard';
import { NvsCalibrationCard } from '../features/station-settings/components/NvsCalibrationCard';
import { LocalControlsCard } from '../features/station-settings/components/LocalControlsCard';
import { DemoAccessManagerCard } from '../features/station-settings/components/DemoAccessManagerCard';
import { GuestSettingsSummary } from '../features/station-settings/components/GuestSettingsSummary';
import { OtaExecutivePanel } from '../features/firmware-update/components/OtaExecutivePanel';
import {
  SETTINGS_TAB_PARAM,
  nextSettingsTabIndex,
  parseSettingsTab,
  settingsPanelId,
  settingsTabId,
  visibleSettingsTabs,
  type SettingsTab,
} from '../features/station-settings/model/settingsTabs';
import { useConfirm } from '../shared/ui/Feedback.providers';
import { userFacingError } from '../shared/lib/userFacingError';

import { UnsavedChangesProvider, createUnsavedRegistry } from '../features/station-settings/model/unsavedChanges';
import { useLeaveGuard } from '../shared/lib/leaveGuard';
export function SettingsPage() {
  const { isDemoUser } = useAuth();
  const { selectedDevice } = useSelectedDevice();
  const [searchParams, setSearchParams] = useSearchParams();
  const [unlinkError, setUnlinkError] = useState<string | null>(null);
  const confirm = useConfirm();
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  // v5.89.0 (WEB-DRAFT-01): quais formulários desta página têm alteração não salva
  const [unsaved] = useState(() => createUnsavedRegistry());
  // v5.90.0 (WEB-DRAFT-01, resto): sair da página por um link (menu) ou fechar a aba também pergunta
  const askLeave = useCallback(
    () =>
      confirm({
        title: 'Sair sem salvar?',
        message: 'Você mudou campos em Configurações e ainda não salvou. Se sair agora, o que foi digitado se perde. Nada muda na estação.',
        confirmLabel: 'Descartar e sair',
        cancelLabel: 'Continuar editando',
        tone: 'danger',
      }),
    [confirm],
  );
  useLeaveGuard(unsaved.hasUnsaved, askLeave);

  if (!selectedDevice) return null;

  // Convidado: resumo só leitura, sem abas e sem campos desabilitados (v5.79.0, UX-24)
  if (isDemoUser) {
    return (
      <div className="space-y-6">
        <PageHeader
          icon={<Settings className="w-5 h-5" />}
          title="Configurações"
          description="Somente leitura para convidados"
          station={{ name: selectedDevice.settings.deviceName, id: selectedDevice.id }}
        />
        <GuestSettingsSummary device={selectedDevice} />
      </div>
    );
  }

  const tabs = visibleSettingsTabs(false);
  const tab = parseSettingsTab(searchParams.get(SETTINGS_TAB_PARAM), false);
  const tabIndex = Math.max(0, tabs.findIndex((t) => t.id === tab));

  // v5.89.0 (WEB-DRAFT-01): trocar de aba desmonta o formulário; com alteração não salva, pergunta antes.
  const selectTab = async (next: SettingsTab): Promise<boolean> => {
    if (next === tab) return true;
    if (unsaved.hasUnsaved()) {
      const discard = await confirm({
        title: 'Descartar as alterações não salvas?',
        message: 'Você mudou campos desta aba e ainda não salvou. Se trocar de aba agora, o que foi digitado se perde. Nada muda na estação.',
        confirmLabel: 'Descartar e trocar de aba',
        cancelLabel: 'Continuar editando',
        tone: 'danger',
      });
      if (!discard) return false;
    }
    const params = new URLSearchParams(searchParams);
    if (next === 'rega') params.delete(SETTINGS_TAB_PARAM);
    else params.set(SETTINGS_TAB_PARAM, next);
    setSearchParams(params, { replace: false });
    return true;
  };

  const onTabKey = (e: KeyboardEvent) => {
    const n = nextSettingsTabIndex(tabIndex, e.key, tabs.length);
    if (n !== tabIndex) {
      e.preventDefault();
      void selectTab(tabs[n].id).then((switched) => {
        if (switched) tabRefs.current[n]?.focus();
      });
    }
  };

  const handleUnlink = async () => {
    setUnlinkError(null);
    // v5.46.0: confirmação no padrão do site (antes: window.confirm do navegador)
    const confirmed = await confirm({
      title: 'Desvincular esta estação?',
      message: `"${selectedDevice.settings.deviceName}" (${selectedDevice.id}) sai da sua lista ativa. O histórico na nuvem é preservado e você pode vinculá-la de novo depois.`,
      confirmLabel: 'Desvincular',
      tone: 'danger',
    });
    if (!confirmed) return;
    try {
      await unlinkDeviceFromCurrentUser(selectedDevice.id);
    } catch (err: unknown) {
      setUnlinkError(
        userFacingError(err, 'Não foi possível desvincular a estação no momento.'),
      );
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        icon={<Settings className="w-5 h-5" />}
        title="Configurações"
        description="Rega, local e previsão, sensor e display, firmware e acesso de convidado"
        station={{ name: selectedDevice.settings.deviceName, id: selectedDevice.id }}
      />

      {/* v5.79.0 (UX-19): abas; a escolhida fica na URL (?aba=) */}
      {/* O foco fica nas abas (uma por vez, com as setas); o contêiner só agrupa e escuta as teclas. */}
      {/* eslint-disable-next-line jsx-a11y/interactive-supports-focus */}
      <div
        role="tablist"
        aria-label="Partes das configurações"
        className="flex flex-wrap gap-1 p-1 rounded-xl bg-sunken max-w-full" /* v5.80.0 (UX-29): quebra linha no celular, nenhuma aba escondida */
        onKeyDown={onTabKey}
        data-testid="settings-tabs"
      >
        {tabs.map((t, i) => {
          const on = t.id === tab;
          const showUpdateDot = t.id === 'firmware' && !!selectedDevice.hasUpdateAvailable;
          return (
            <button
              key={t.id}
              ref={(el) => { tabRefs.current[i] = el; }}
              id={settingsTabId(t.id)}
              type="button"
              role="tab"
              aria-selected={on}
              aria-controls={settingsPanelId(t.id)}
              tabIndex={on ? 0 : -1}
              onClick={() => void selectTab(t.id)}
              className={cn(
                'shrink-0 inline-flex items-center gap-1.5 h-9 px-3.5 rounded-lg text-sm font-bold whitespace-nowrap transition',
                'focus-visible:outline focus-visible:outline-2 focus-visible:outline-focus',
                on ? 'bg-surface text-brand shadow-sm' : 'text-ink-muted hover:text-ink',
              )}
            >
              {t.label}
              {showUpdateDot && (
                <span className="w-2 h-2 rounded-full bg-[#00E676]" aria-label="atualização disponível" />
              )}
            </button>
          );
        })}
      </div>

      <UnsavedChangesProvider report={unsaved.report}>
      <div
        role="tabpanel"
        id={settingsPanelId(tab)}
        aria-labelledby={settingsTabId(tab)}
        className="space-y-6"
        data-testid={`settings-panel-${tab}`}
      >
        {tab === 'rega' && (
          <>
            <OperationalSettingsCard device={selectedDevice} />

            {/* Remover a estação da lista (fica no fim da aba Rega) */}
            <div className="bg-surface rounded-2xl border border-red-200 p-5 shadow-sm space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <h3 className="text-sm font-extrabold text-danger flex items-center gap-2">
                    <ShieldAlert className="w-4 h-4" />
                    <span>Remover a estação da minha lista</span>
                  </h3>
                  <p className="text-xs text-ink-muted mt-0.5">
                    {`Oculta ${selectedDevice.id} da sua lista. O histórico fica guardado e você pode adicioná-la de novo pelo número de série.`}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={handleUnlink}
                  className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border border-red-300 text-danger hover:bg-red-50 text-xs font-extrabold transition"
                >
                  <Unlink className="w-4 h-4" />
                  <span>Desvincular estação</span>
                </button>
              </div>

              {unlinkError && (
                <div className="p-3 rounded-xl bg-red-50 border border-red-200 flex items-center gap-2 text-xs font-semibold text-danger">
                  <AlertCircle className="w-4 h-4 shrink-0" />
                  <span>{unlinkError}</span>
                </div>
              )}
            </div>
          </>
        )}

        {tab === 'local' && (
          <div id="localizacao" className="scroll-mt-40">
            <StationLocationCard device={selectedDevice} />
          </div>
        )}

        {tab === 'estacao' && (
          <>
            <NvsCalibrationCard device={selectedDevice} />
            {/* v5.41.0: display e botões físicos da estação (firmware 5.27.0) */}
            <div id="display-botoes" className="scroll-mt-40">
              <LocalControlsCard device={selectedDevice} />
            </div>
          </>
        )}

        {tab === 'firmware' && (
          <div id="firmware" className="scroll-mt-40">
            <OtaExecutivePanel device={selectedDevice} />
          </div>
        )}

        {tab === 'convidado' && <DemoAccessManagerCard device={selectedDevice} />}
      </div>
      </UnsavedChangesProvider>
    </div>
  );
}
