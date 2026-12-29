/**
 * web 5.89.0 (WEB-A11Y-02/03): contraste do texto sobre fundo colorido e nome acessível que contém
 * o texto visível. Exercita as funções de verdade.
 */
import { describe, expect, it } from 'vitest';
import { AA_SMALL_TEXT, contrastRatio, readableTextOn, relativeLuminance } from '../shared/lib/contrast';
import { COMMAND_STEPS } from '../features/about/CommandTimeline';
import { chipAccessibleName } from '../features/telemetry/components/TelemetryChartCard';

describe('WEB-589-30 contraste pela fórmula da WCAG', () => {
  it('WEB-589-30a valores de referência: preto e branco 21:1, cor igual 1:1', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21, 5);
    expect(contrastRatio('#fff', '#FFFFFF')).toBeCloseTo(1, 5);
    expect(relativeLuminance('#000')).toBe(0);
    expect(relativeLuminance('#ffffff')).toBeCloseTo(1, 5);
    // #767676 sobre branco é o cinza-limite conhecido do AA (4,54:1)
    expect(contrastRatio('#767676', '#ffffff')).toBeCloseTo(4.54, 2);
  });

  it('WEB-589-30b cor inválida não quebra: null no cálculo e branco como texto', () => {
    for (const lixo of ['', 'verde', '#12', '#gggggg', 'rgb(0,0,0)']) {
      expect(relativeLuminance(lixo)).toBeNull();
      expect(contrastRatio(lixo, '#fff')).toBeNull();
      expect(readableTextOn(lixo)).toBe('#ffffff');
    }
  });

  it('WEB-589-30c mantém o branco onde ele já passa e troca para preto onde não passa', () => {
    expect(readableTextOn('#1976D2')).toBe('#ffffff'); // azul: branco dá 4,6:1
    expect(readableTextOn('#F57C00')).toBe('#000000'); // laranja: branco dava 2,6:1
    expect(readableTextOn('#558B2F')).toBe('#000000'); // verde-limão: branco dava 4,1:1
    expect(readableTextOn('#ffffff')).toBe('#000000');
    expect(readableTextOn('#000000')).toBe('#ffffff');
  });

  it('WEB-589-30d toda barra da linha do tempo do comando (Sobre) tem texto com pelo menos 4,5:1', () => {
    expect(COMMAND_STEPS.length).toBeGreaterThanOrEqual(5);
    for (const step of COMMAND_STEPS) {
      const ratio = contrastRatio(readableTextOn(step.color), step.color);
      expect(ratio, `${step.label} ${step.color}`).not.toBeNull();
      expect(ratio as number, `${step.label} ${step.color}`).toBeGreaterThanOrEqual(AA_SMALL_TEXT);
    }
  });
});

describe('WEB-589-31 nome acessível dos chips do gráfico contém o texto visível', () => {
  it('WEB-589-31a mantém o nome completo quando ele já contém o texto do chip', () => {
    expect(chipAccessibleName('Solo', 'Umidade do solo (%)')).toBe('Umidade do solo (%)');
    expect(chipAccessibleName('Pressão', 'Pressão (hPa)')).toBe('Pressão (hPa)');
  });

  it('WEB-589-31b põe o texto do chip na frente quando o nome completo não o contém', () => {
    expect(chipAccessibleName('Luz', 'Luminosidade (%)')).toBe('Luz: Luminosidade (%)');
    expect(chipAccessibleName(' UV ', 'Índice ultravioleta')).toBe('UV: Índice ultravioleta');
  });
});
