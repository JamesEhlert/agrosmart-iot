/**
 * ARQUIVO: src/shared/lib/contrast.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-A11Y-02)
 * PROPÓSITO: Contraste entre duas cores pela fórmula da WCAG 2.1, para escolher a cor do texto
 *            que vai em cima de um fundo colorido vindo de dados (ex.: as barras da linha do tempo
 *            do comando, na Sobre). Texto pequeno precisa de pelo menos 4,5:1.
 */
function channel(v: number): number {
  const s = v / 255;
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

/** Luminância relativa (0 = preto, 1 = branco) de uma cor `#rgb` ou `#rrggbb`. Cor inválida: null. */
export function relativeLuminance(hex: string): number | null {
  const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const h = m[1].length === 3 ? m[1].split('').map((c) => c + c).join('') : m[1];
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

/** Razão de contraste (1 a 21). Cor inválida: null. */
export function contrastRatio(a: string, b: string): number | null {
  const la = relativeLuminance(a);
  const lb = relativeLuminance(b);
  if (la === null || lb === null) return null;
  const [hi, lo] = la >= lb ? [la, lb] : [lb, la];
  return (hi + 0.05) / (lo + 0.05);
}

export const AA_SMALL_TEXT = 4.5;

/**
 * Cor do texto para um fundo: branco quando o branco já passa de 4,5:1 (mantém o visual do site);
 * senão, a que contrastar mais entre branco e preto. Fundo inválido: branco.
 */
export function readableTextOn(background: string): '#ffffff' | '#000000' {
  const white = contrastRatio('#ffffff', background);
  const black = contrastRatio('#000000', background);
  if (white === null || black === null) return '#ffffff';
  if (white >= AA_SMALL_TEXT) return '#ffffff';
  return black > white ? '#000000' : '#ffffff';
}
