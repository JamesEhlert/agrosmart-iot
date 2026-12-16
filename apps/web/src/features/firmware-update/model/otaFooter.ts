/**
 * ARQUIVO: src/features/firmware-update/model/otaFooter.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.82.0 (WEB-OTA-VERIFIED-01)
 * PROPÓSITO: Texto das versões no rodapé do painel de atualização.
 *
 * No TB-42 (13/12) o rodapé mostrou "Alvo: v5.33.2 • Verificado: v5.33.1" durante o OTA: o
 * "verificado" é a última versão que a estação aprovou (ali, a build de teste queimada), não a do
 * OTA em curso. Regra: "Verificado" só aparece quando é a própria versão alvo; em qualquer outro
 * caso (OTA em andamento, falhou, voltou), mostra a versão que a estação informa na conexão.
 */
function norm(v: string | null | undefined): string {
  return (v ?? '').trim().replace(/^[vV]/, '');
}

export function otaFooterVersionText(p: {
  targetVersion: string | null | undefined;
  verifiedFw: string | null | undefined;
  currentFw: string | null | undefined;
  inProgress: boolean;
}): string {
  const target = norm(p.targetVersion);
  const verified = norm(p.verifiedFw);
  const current = norm(p.currentFw);
  const parts = [`Alvo: v${target}`];
  if (!p.inProgress && verified && verified === target) {
    parts.push(`Verificado: v${verified}`);
  } else if (current) {
    parts.push(`Versão atual: v${current}`);
  }
  return parts.join(' • ');
}
