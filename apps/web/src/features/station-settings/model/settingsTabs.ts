/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/model/settingsTabs.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * VERSÃO: v5.79.0 (UX-19)
 * PROPÓSITO: Abas da página Configurações. A aba fica na URL (`/settings?aba=firmware`), então
 *            o sininho, o link "mudar em Configurações" e o botão Voltar do navegador levam à
 *            aba certa. Regras puras, testadas em web_579.test.ts.
 * =====================================================================================
 */

export type SettingsTab = 'rega' | 'local' | 'estacao' | 'firmware' | 'convidado';

export interface SettingsTabInfo {
  id: SettingsTab;
  label: string;
  /** Só o titular vê (o convidado nunca recebe a aba). */
  ownerOnly: boolean;
}

export const SETTINGS_TABS: readonly SettingsTabInfo[] = [
  { id: 'rega', label: 'Rega', ownerOnly: false },
  { id: 'local', label: 'Local e previsão', ownerOnly: false },
  { id: 'estacao', label: 'Sensor e display', ownerOnly: false },
  { id: 'firmware', label: 'Firmware', ownerOnly: false },
  { id: 'convidado', label: 'Convidado', ownerOnly: true },
];

export const DEFAULT_SETTINGS_TAB: SettingsTab = 'rega';
export const SETTINGS_TAB_PARAM = 'aba';

/** Abas que esta pessoa pode ver. */
export function visibleSettingsTabs(isDemoUser: boolean): SettingsTabInfo[] {
  return SETTINGS_TABS.filter((t) => !t.ownerOnly || !isDemoUser);
}

/** Valor da URL → aba válida para esta pessoa (desconhecida ou proibida = Rega). */
export function parseSettingsTab(raw: string | null | undefined, isDemoUser: boolean): SettingsTab {
  const found = visibleSettingsTabs(isDemoUser).find((t) => t.id === raw);
  return found ? found.id : DEFAULT_SETTINGS_TAB;
}

/** Endereço de uma aba, para links (`<Link to>` e `navigate`). */
export function settingsHref(tab: SettingsTab): string {
  return tab === DEFAULT_SETTINGS_TAB ? '/settings' : `/settings?${SETTINGS_TAB_PARAM}=${tab}`;
}

/** Âncoras antigas (sininho, links) → aba onde o cartão mora agora. */
export const SETTINGS_ANCHOR_TAB: Readonly<Record<string, SettingsTab>> = {
  'tempo-padrao-rega': 'rega',
  localizacao: 'local',
  'display-botoes': 'estacao',
  firmware: 'firmware',
};

/** Próxima aba com as setas (circular), como no padrão de abas do WAI-ARIA. */
export function nextSettingsTabIndex(current: number, key: string, total: number): number {
  if (key === 'ArrowRight') return (current + 1) % total;
  if (key === 'ArrowLeft') return (current - 1 + total) % total;
  if (key === 'Home') return 0;
  if (key === 'End') return total - 1;
  return current;
}

/** ids DOM da aba e do painel (aria-controls / aria-labelledby). */
export const settingsTabId = (t: SettingsTab) => `config-aba-${t}`;
export const settingsPanelId = (t: SettingsTab) => `config-painel-${t}`;

/** Intervalo de envio em texto curto: 30000 → "30 s", 600000 → "10 min", 5400000 → "1 h 30 min". */
export function formatSendInterval(ms: number | null | undefined): string {
  if (typeof ms !== 'number' || !Number.isFinite(ms) || ms <= 0) return 'não informado';
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s} s`;
  const min = Math.round(s / 60);
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  const rest = min % 60;
  return rest ? `${h} h ${rest} min` : `${h} h`;
}
