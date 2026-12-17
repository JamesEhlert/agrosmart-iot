/**
 * =====================================================================================
 * ARQUIVO: src/features/notifications/components/NotificationBell.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-17T17:30:00Z (UTC)
 * VERSÃO: v5.83.0 (novas x lidas à vista, dispensar, limpar tudo, botão de ir ao problema);
 *         v5.57.0 (links levam ao cartão certo, com destaque); v5.42.0
 * PROPÓSITO: Sino do cabeçalho com contador e painel de notificações.
 *            - "Novas" (com fundo e barra na cor da gravidade) e "Lidas" (apagadas): marcar como
 *              lida muda o aviso de grupo, então dá para VER que funcionou (relato de 17/12:
 *              "clico em marcar todas e não acontece nada"; só o contador mudava).
 *            - X em cada aviso tira do painel; "Limpar tudo" tira todos; "Mostrar dispensados"
 *              traz de volta. Um problema dispensado que acontecer de novo reaparece sozinho.
 *            - Cada aviso tem um botão com o destino escrito ("Ver nos logs"), além de a linha
 *              inteira ser clicável: marca como lido, troca de tela e pisca o cartão certo.
 *            - Nada é apagado no servidor: o registro oficial é a tela de Logs.
 *            Acessível: Esc fecha, foco visível, contador e mudanças lidos pelo leitor de tela.
 *            No celular o painel ocupa a largura da tela.
 * =====================================================================================
 */

import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertOctagon, AlertTriangle, ArrowRight, Bell, BellRing, CheckCheck, CheckCircle2, Info, PartyPopper, RotateCcw, Trash2, X } from 'lucide-react';
import type { DeviceModel } from '../../devices/model/device.types';
import { useNotifications } from '../hooks/useNotifications';
import type { AppNotification, NotificationSeverity } from '../model/notifications';
import { formatAge } from '../../../shared/lib/relativeTime';
import { revealAnchor } from '../../../shared/lib/revealAnchor';

const SEVERITY_STYLE: Record<NotificationSeverity, { icon: typeof Info; box: string; bar: string; label: string }> = {
  critical: { icon: AlertOctagon, box: 'bg-red-50 text-danger', bar: 'bg-danger', label: 'Crítico' },
  warning: { icon: AlertTriangle, box: 'bg-amber-50 text-warning', bar: 'bg-[#F57C00]', label: 'Atenção' },
  info: { icon: Info, box: 'bg-info-tint text-info', bar: 'bg-info', label: 'Informação' },
  success: { icon: CheckCircle2, box: 'bg-brand-tint text-brand', bar: 'bg-brand', label: 'Concluído' },
};

/** Quanto tempo a frase de retorno ("2 avisos marcados como lidos") fica na tela. */
export const NOTIFICATION_FEEDBACK_MS = 3500;

export function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

interface Props {
  device: DeviceModel | null;
  isDemo: boolean;
}

type RowMode = 'fresh' | 'seen' | 'dismissed';

export function NotificationBell({ device, isDemo }: Props) {
  const { groups, unread, markRead, markAllRead, dismiss, restore, dismissAll, restoreAll } = useNotifications(device, isDemo);
  const [open, setOpen] = useState(false);
  const [showDismissed, setShowDismissed] = useState(false);
  const [feedback, setFeedback] = useState('');
  const boxRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (!open) return undefined;
    const onDoc = (e: MouseEvent | TouchEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('touchstart', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('touchstart', onDoc);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  useEffect(() => {
    if (!feedback) return undefined;
    const id = window.setTimeout(() => setFeedback(''), NOTIFICATION_FEEDBACK_MS);
    return () => window.clearTimeout(id);
  }, [feedback]);

  const { fresh, seen, dismissed } = groups;
  const visibleCount = fresh.length + seen.length;
  const hasCritical = fresh.some((n) => n.severity === 'critical');
  const BellIcon = unread > 0 ? BellRing : Bell;

  const go = (n: AppNotification) => {
    markRead([n.id]);
    setOpen(false);
    if (!n.link) return;
    // v5.57.0: troca de página (se precisar) e leva até o cartão certo, com destaque.
    // Antes, quem já estava na página clicava e nada acontecia.
    navigate(n.link.to);
    if (n.link.anchors?.length) void revealAnchor(n.link.anchors);
  };

  const onMarkAll = () => {
    const n = fresh.length;
    markAllRead();
    setFeedback(`${plural(n, 'aviso marcado como lido', 'avisos marcados como lidos')}.`);
  };
  const onDismissAll = () => {
    const n = visibleCount;
    dismissAll();
    setShowDismissed(false);
    setFeedback(`${plural(n, 'aviso dispensado', 'avisos dispensados')}. Use "Mostrar dispensados" para trazer de volta.`);
  };
  const onDismiss = (n: AppNotification) => {
    dismiss([n.id]);
    setFeedback(`"${n.title}" dispensado.`);
  };
  const onRestore = (n: AppNotification) => {
    restore([n.id]);
    setFeedback(`"${n.title}" voltou para a lista.`);
  };

  const renderItem = (n: AppNotification, mode: RowMode) => {
    const st = SEVERITY_STYLE[n.severity];
    const Icon = st.icon;
    const isFresh = mode === 'fresh';
    return (
      <li
        key={n.id}
        data-testid="notification-item"
        data-state={mode}
        className={`group/item relative flex items-stretch rounded-xl overflow-hidden transition ${
          isFresh ? 'bg-subtle border border-line' : 'border border-transparent'
        }`}
      >
        <span aria-hidden="true" className={`w-1 shrink-0 ${isFresh ? st.bar : 'bg-transparent'}`} />
        <button
          type="button"
          onClick={() => go(n)}
          className={`min-w-0 flex-1 text-left flex gap-3 pl-2.5 pr-1 py-2.5 transition hover:bg-sunken focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-focus ${
            isFresh ? '' : 'opacity-75'
          }`}
        >
          <span className={`shrink-0 w-8 h-8 rounded-lg flex items-center justify-center ${st.box}`}>
            <Icon className="w-4 h-4" aria-hidden="true" />
          </span>
          <span className="min-w-0 flex-1">
            <span className={`block text-[13px] text-ink leading-snug ${isFresh ? 'font-extrabold' : 'font-semibold'}`}>
              <span className="sr-only">{isFresh ? 'Novo aviso. ' : mode === 'seen' ? 'Aviso lido. ' : 'Aviso dispensado. '}{st.label}: </span>
              {n.title}
            </span>
            <span className="block text-xs text-ink-soft leading-snug mt-0.5 line-clamp-3">{n.body}</span>
            <span className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 mt-1.5">
              <span className="text-[11px] font-semibold text-ink-muted">{n.at ? formatAge(n.at) : 'acontecendo agora'}</span>
              {n.link && (
                <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-brand-tint text-brand-strong text-xs font-bold group-hover/item:bg-brand-soft">
                  {n.link.label} <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                </span>
              )}
            </span>
          </span>
        </button>
        {mode === 'dismissed' ? (
          <button
            type="button"
            onClick={() => onRestore(n)}
            aria-label={`Trazer de volta: ${n.title}`}
            title="Trazer de volta para a lista"
            data-testid="notification-restore"
            className="shrink-0 self-start m-1.5 w-8 h-8 rounded-lg flex items-center justify-center text-ink-muted hover:bg-sunken hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            <RotateCcw className="w-4 h-4" aria-hidden="true" />
          </button>
        ) : (
          <button
            type="button"
            onClick={() => onDismiss(n)}
            aria-label={`Dispensar: ${n.title}`}
            title="Dispensar este aviso"
            data-testid="notification-dismiss"
            className="shrink-0 self-start m-1.5 w-8 h-8 rounded-lg flex items-center justify-center text-ink-muted hover:bg-sunken hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        )}
      </li>
    );
  };

  const groupTitle = 'px-1 pt-2 pb-1 text-[11px] font-extrabold uppercase tracking-wider text-ink-muted';

  return (
    <div className="relative" ref={boxRef}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={unread > 0 ? `Notificações: ${unread} não lida(s)` : 'Notificações: nenhuma nova'}
        title="Notificações"
        data-testid="notification-bell"
        className="relative inline-flex items-center justify-center w-10 h-10 tap-target rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-white transition"
      >
        <BellIcon className="w-[18px] h-[18px]" />
        {unread > 0 && (
          <span
            data-testid="notification-count"
            className={`absolute -top-1.5 -right-1.5 min-w-[20px] h-5 px-1 rounded-full text-xs font-extrabold flex items-center justify-center ring-2 ring-[#1B5E20] ${
              hasCritical ? 'bg-danger text-white' : 'bg-[#00E676] text-[#0B3D0F]'
            }`}
          >
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Notificações"
          className="fixed sm:absolute left-2 right-2 sm:left-auto sm:right-0 top-[64px] sm:top-auto sm:mt-2 sm:w-[400px] max-h-[75vh] flex flex-col rounded-2xl border border-line bg-surface text-ink shadow-2xl z-50 overflow-hidden anim-pop origin-top-right"
        >
          <div className="flex items-start justify-between gap-2 px-4 pt-3 pb-2">
            <div>
              <p className="text-sm font-extrabold">Notificações</p>
              <p className="text-xs text-ink-muted" data-testid="notification-summary">
                {unread > 0 ? plural(unread, 'nova', 'novas') : visibleCount > 0 ? 'Nenhuma nova' : 'Tudo em dia'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Fechar notificações"
              className="p-1.5 rounded-lg text-ink-muted hover:bg-sunken"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {visibleCount > 0 && (
            <div className="flex flex-wrap items-center gap-2 px-4 pb-3 border-b border-line">
              <button
                type="button"
                onClick={onMarkAll}
                disabled={fresh.length === 0}
                data-testid="notification-mark-all"
                className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg border border-line text-xs font-bold text-brand-strong hover:bg-brand-tint disabled:opacity-50 disabled:hover:bg-transparent disabled:cursor-default"
              >
                <CheckCheck className="w-3.5 h-3.5" aria-hidden="true" /> Marcar todas como lidas
              </button>
              <button
                type="button"
                onClick={onDismissAll}
                data-testid="notification-clear-all"
                className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg border border-line text-xs font-bold text-ink-muted hover:bg-sunken hover:text-ink"
              >
                <Trash2 className="w-3.5 h-3.5" aria-hidden="true" /> Limpar tudo
              </button>
            </div>
          )}
          {visibleCount === 0 && <div className="border-b border-line" />}

          <p role="status" aria-live="polite" data-testid="notification-feedback"
            className={feedback ? 'px-4 py-2 text-xs font-bold text-brand-strong bg-brand-tint' : 'sr-only'}>
            {feedback}
          </p>

          <div className="overflow-y-auto p-2" data-testid="notification-panel">
            {visibleCount === 0 && (
              <div className="flex flex-col items-center text-center px-6 py-8">
                <span className="w-12 h-12 rounded-2xl bg-brand-tint text-brand flex items-center justify-center">
                  <PartyPopper className="w-6 h-6" />
                </span>
                <p className="mt-3 text-sm font-extrabold">{dismissed.length > 0 ? 'Painel limpo' : 'Tudo certo por aqui'}</p>
                <p className="text-xs text-ink-muted mt-1">
                  {dismissed.length > 0
                    ? 'Você dispensou os avisos. Um problema que acontecer de novo volta a aparecer aqui.'
                    : 'Avisos de sensores, agendas, chuva, firmware e falhas aparecem neste painel.'}
                </p>
              </div>
            )}
            {fresh.length > 0 && (
              <>
                <p className={groupTitle}>Novas</p>
                <ul className="space-y-1.5" data-testid="notification-fresh">{fresh.map((n) => renderItem(n, 'fresh'))}</ul>
              </>
            )}
            {seen.length > 0 && (
              <>
                <p className={`${groupTitle} ${fresh.length > 0 ? 'mt-2' : ''}`}>Lidas</p>
                <ul className="space-y-0.5" data-testid="notification-seen">{seen.map((n) => renderItem(n, 'seen'))}</ul>
              </>
            )}
            {dismissed.length > 0 && (
              <div className="mt-2 pt-2 border-t border-line">
                <div className="flex flex-wrap items-center justify-between gap-2 px-1">
                  <button
                    type="button"
                    onClick={() => setShowDismissed((v) => !v)}
                    aria-expanded={showDismissed}
                    data-testid="notification-toggle-dismissed"
                    className="text-xs font-bold text-brand hover:text-brand-strong underline underline-offset-2 py-1"
                  >
                    {showDismissed ? 'Ocultar dispensados' : `Mostrar ${plural(dismissed.length, 'dispensado', 'dispensados')}`}
                  </button>
                  {showDismissed && (
                    <button
                      type="button"
                      onClick={() => { const n = dismissed.length; restoreAll(); setShowDismissed(false); setFeedback(`${plural(n, 'aviso voltou', 'avisos voltaram')} para a lista.`); }}
                      className="inline-flex items-center gap-1 text-xs font-bold text-ink-muted hover:text-ink py-1"
                    >
                      <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" /> Trazer todos de volta
                    </button>
                  )}
                </div>
                {showDismissed && (
                  <ul className="mt-1 space-y-0.5" data-testid="notification-dismissed">{dismissed.map((n) => renderItem(n, 'dismissed'))}</ul>
                )}
              </div>
            )}
          </div>
          <p className="px-4 py-2 border-t border-line text-[11px] text-ink-muted">
            Lidas e dispensadas ficam salvas só neste navegador. O registro completo está em Logs &amp; auditoria.
          </p>
        </div>
      )}
    </div>
  );
}
