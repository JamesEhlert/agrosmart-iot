/**
 * ARQUIVO: src/features/guest/components/GuestTour.tsx — v5.53.0
 * Tour de 3 passos do convidado: abre sozinho uma vez por passe (logo que a estação carrega)
 * e de novo pelo botão "Como funciona" da faixa do topo. Pode ser pulado a qualquer momento
 * (Esc, X, "Pular" ou "voltar" do Android). Cada passo leva à tela de que fala.
 * v5.54.0: atalho do passo 2 rola direto até o controle da válvula no Monitor.
 */
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { Dialog } from '../../../shared/ui/Dialog';
import { Button } from '../../../shared/ui/Button';
import { logWebDiagnostic } from '../../../shared/lib/diagnostics';
import { useAuth } from '../../auth/hooks/useAuth';
import { useSelectedDevice } from '../../devices/hooks/useSelectedDevice';
import { GUEST_TOUR_STEPS, tourSeenMark } from '../model/guestSession';

export const GUEST_TOUR_EVENT = 'agrosmart:guest-tour';
const SEEN_KEY = 'agrosmart.guestTourSeen';
const AUTO_OPEN_DELAY_MS = 800;

/** Abre o tour de qualquer lugar (mesmo padrão da paleta de comandos). */
export function openGuestTour(): void {
  window.dispatchEvent(new CustomEvent(GUEST_TOUR_EVENT));
}

/**
 * Rola até a âncora depois da troca de tela (a página pode ainda estar carregando:
 * tenta por até 3 s). Respeita "reduzir movimento". Exportado para teste.
 */
export function scrollToAnchorWhenReady(id: string, doc: Document = document, tries = 20, delayMs = 150): void {
  const el = doc.getElementById(id);
  if (el) {
    const reduce = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
    return;
  }
  if (tries > 0) window.setTimeout(() => scrollToAnchorWhenReady(id, doc, tries - 1, delayMs), delayMs);
}

function readSeen(): string | null {
  try { return sessionStorage.getItem(SEEN_KEY); } catch { return null; }
}
function writeSeen(mark: string): void {
  try { sessionStorage.setItem(SEEN_KEY, mark); } catch { /* sem sessionStorage: o tour pode reaparecer */ }
}

export function GuestTour() {
  const { isDemoUser, demoSessionId } = useAuth();
  const { selectedDevice } = useSelectedDevice();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);
  // Foco inicial no botão principal (e não no X): Enter avança o tour.
  const primaryRef = useRef<HTMLButtonElement>(null);
  const hasDevice = Boolean(selectedDevice);

  useEffect(() => {
    if (!isDemoUser) return;
    const onOpen = () => {
      setStep(0);
      setOpen(true);
      logWebDiagnostic('INFO', 'guest.tour', { action: 'open' });
    };
    window.addEventListener(GUEST_TOUR_EVENT, onOpen);
    return () => window.removeEventListener(GUEST_TOUR_EVENT, onOpen);
  }, [isDemoUser]);

  // Primeira vez neste passe: abre sozinho depois que a estação carregou.
  useEffect(() => {
    const mark = tourSeenMark(demoSessionId);
    if (!isDemoUser || !hasDevice || !mark || readSeen() === mark) return;
    const t = window.setTimeout(() => {
      writeSeen(mark);
      setStep(0);
      setOpen(true);
      logWebDiagnostic('INFO', 'guest.tour', { action: 'auto_open' });
    }, AUTO_OPEN_DELAY_MS);
    return () => window.clearTimeout(t);
  }, [isDemoUser, hasDevice, demoSessionId]);

  if (!isDemoUser) return null;

  const total = GUEST_TOUR_STEPS.length;
  const current = GUEST_TOUR_STEPS[Math.min(step, total - 1)];
  const last = step >= total - 1;
  const close = (action: 'skip' | 'finish' | 'goto' | 'shortcut') => {
    setOpen(false);
    logWebDiagnostic('INFO', 'guest.tour', { action, step: step + 1 });
  };

  return (
    <Dialog
      open={open}
      onClose={() => close('skip')}
      eyebrow={`Tour do convidado · ${step + 1} de ${total}`}
      title={current.title}
      initialFocus={primaryRef}
      footer={(
        <>
          {!last && <Button variant="ghost" size="sm" onClick={() => close('skip')}>Pular</Button>}
          {step > 0 && <Button variant="secondary" size="sm" onClick={() => setStep((s) => Math.max(0, s - 1))}>Voltar</Button>}
          {last
            ? <Button ref={primaryRef} variant="primary" size="sm" onClick={() => close('finish')}>Começar a explorar</Button>
            : <Button ref={primaryRef} variant="primary" size="sm" onClick={() => setStep((s) => Math.min(total - 1, s + 1))}>Próximo</Button>}
        </>
      )}
    >
      <div className="space-y-3 text-sm text-ink" data-testid="guest-tour" data-step={current.id}>
        {current.paragraphs.map((p) => <p key={p}>{p}</p>)}
        {current.shortcut && (
          <button type="button"
            onClick={() => {
              const sc = current.shortcut;
              if (!sc) return;
              navigate(sc.route);
              close('shortcut');
              // espera a troca de tela (que volta ao topo) e então rola até o cartão
              window.setTimeout(() => scrollToAnchorWhenReady(sc.anchor), 250);
            }}
            className="flex w-full items-center justify-between gap-2 rounded-xl border border-brand/40 bg-emerald-50 px-3 py-2 text-sm font-bold text-brand-strong hover:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-brand">
            {current.shortcut.label}
            <ArrowRight className="w-4 h-4" aria-hidden="true" />
          </button>
        )}
        <button type="button"
          onClick={() => { navigate(current.route); close('goto'); }}
          className="inline-flex items-center gap-1 text-sm font-bold text-brand hover:underline underline-offset-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand rounded">
          {current.routeLabel}
          <ArrowRight className="w-4 h-4" aria-hidden="true" />
        </button>
        <div className="flex gap-1.5 pt-1" aria-hidden="true">
          {GUEST_TOUR_STEPS.map((s, i) => (
            <span key={s.id} className={i === step ? 'h-1.5 w-6 rounded-full bg-brand' : 'h-1.5 w-1.5 rounded-full bg-slate-300'} />
          ))}
        </div>
      </div>
    </Dialog>
  );
}
