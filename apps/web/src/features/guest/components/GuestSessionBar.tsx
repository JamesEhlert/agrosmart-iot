/**
 * ARQUIVO: src/features/guest/components/GuestSessionBar.tsx — v5.53.0
 * Faixa fina do convidado no topo: até que horas o passe vale e quanto tempo resta (no
 * relógio de quem está usando). Nos últimos 10 min fica em cor de atenção. O botão
 * "Como funciona" reabre o tour. Só informa: quem encerra a sessão é o servidor.
 */
import { useEffect, useState } from 'react';
import { Clock, Compass } from 'lucide-react';
import { useAuth } from '../../auth/hooks/useAuth';
import { useSelectedDevice } from '../../devices/hooks/useSelectedDevice';
import { describeGuestSession, guestSessionText } from '../model/guestSession';
import { openGuestTour } from './GuestTour';

export function GuestSessionBar() {
  const { isDemoUser } = useAuth();
  const { selectedDevice } = useSelectedDevice();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!isDemoUser) return;
    const id = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(id);
  }, [isDemoUser]);

  if (!isDemoUser || !selectedDevice) return null;
  const view = describeGuestSession(selectedDevice.settings.demoExpiresEpoch, now);
  const ending = view.level === 'ending' || view.level === 'expired';

  return (
    <div role="status" data-testid="guest-session-bar" data-level={view.level}
      className={ending
        ? 'bg-amber-50 border-b border-amber-300 text-warning-strong px-4 lg:px-8 py-1.5 text-xs sm:text-sm font-semibold flex flex-wrap items-center gap-x-3 gap-y-1'
        : 'bg-emerald-50 border-b border-emerald-200 text-emerald-900 px-4 lg:px-8 py-1.5 text-xs sm:text-sm font-semibold flex flex-wrap items-center gap-x-3 gap-y-1'}>
      <Clock className="w-4 h-4 shrink-0" aria-hidden="true" />
      <span className="flex-1 min-w-[12rem]">{guestSessionText(view)}</span>
      <button type="button" onClick={openGuestTour}
        className="inline-flex items-center gap-1 rounded-lg px-2 py-1 font-bold underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400">
        <Compass className="w-4 h-4" aria-hidden="true" />
        Como funciona
      </button>
    </div>
  );
}
