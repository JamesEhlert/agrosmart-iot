/**
 * ARQUIVO: src/features/station-settings/model/unsavedChanges.tsx
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-DRAFT-01)
 * PROPÓSITO: Em Configurações, cada aba monta só o seu formulário; trocar de aba desmonta o
 *            formulário e o que foi digitado sem salvar sumia calado. Aqui os formulários avisam a
 *            página quando têm alteração não salva, e a página pergunta antes de trocar de aba.
 *            Nada é salvo sozinho e nenhum rascunho passa para outra estação ou conta.
 */
import { createContext, useContext, useEffect, type ReactNode } from 'react';

type Report = (formId: string, dirty: boolean) => void;

const UnsavedChangesContext = createContext<Report>(() => undefined);

export function UnsavedChangesProvider({ report, children }: { report: Report; children: ReactNode }) {
  return <UnsavedChangesContext.Provider value={report}>{children}</UnsavedChangesContext.Provider>;
}

/** O formulário chama a cada desenho com a comparação "rascunho ≠ salvo". Ao sair da tela, limpa a marca. */
export function useReportUnsaved(formId: string, dirty: boolean): void {
  const report = useContext(UnsavedChangesContext);
  useEffect(() => {
    report(formId, dirty);
    return () => report(formId, false);
  }, [report, formId, dirty]);
}

/** Registro simples de quais formulários têm alteração não salva (função pura: é ela que os testes exercitam). */
export function createUnsavedRegistry() {
  const dirtyForms = new Set<string>();
  return {
    report(formId: string, dirty: boolean): void {
      if (dirty) dirtyForms.add(formId);
      else dirtyForms.delete(formId);
    },
    hasUnsaved: (): boolean => dirtyForms.size > 0,
    list: (): string[] => [...dirtyForms].sort(),
  };
}

/** Rascunho da aba Rega ≠ o que está salvo? O nome compara sem os espaços das pontas (é assim que é gravado). */
export function isOperationalDraftDirty(
  draft: { deviceName: string; targetMoisture: number; manualSeconds: number },
  saved: { deviceName: string; targetMoisture: number; manualDurationS: number },
): boolean {
  return (
    draft.deviceName.trim() !== saved.deviceName.trim() ||
    draft.targetMoisture !== saved.targetMoisture ||
    draft.manualSeconds !== saved.manualDurationS
  );
}

/** Rascunho da calibração ≠ o que a estação informa? */
export function isCalibrationDraftDirty(
  draft: { intervalMs: number; dry: number; wet: number },
  baseline: { intervalMs: number; dry: number; wet: number },
): boolean {
  return draft.intervalMs !== baseline.intervalMs || draft.dry !== baseline.dry || draft.wet !== baseline.wet;
}

/** Rascunho do local ≠ o que está salvo? Latitude e longitude comparam como número ("-23.50" = "-23.5"). */
export function isLocationDraftDirty(
  draft: { enableWeather: boolean; latStr: string; lonStr: string; timezoneOffset: number; locationLabel: string },
  saved: { enableWeatherControl: boolean; latitude: number; longitude: number; timezoneOffset: number; locationLabel: string },
): boolean {
  const sameNumber = (text: string, value: number) => {
    const n = Number(text.trim().replace(',', '.'));
    return text.trim() !== '' && Number.isFinite(n) && n === value;
  };
  return (
    draft.enableWeather !== saved.enableWeatherControl ||
    !sameNumber(draft.latStr, saved.latitude) ||
    !sameNumber(draft.lonStr, saved.longitude) ||
    draft.timezoneOffset !== saved.timezoneOffset ||
    draft.locationLabel.trim() !== (saved.locationLabel ?? '').trim()
  );
}
