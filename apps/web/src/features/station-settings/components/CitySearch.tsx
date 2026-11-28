/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/components/CitySearch.tsx
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.49.0
 * PROPÓSITO: Campo de busca de cidades com autocompletar (padrão combobox WAI-ARIA):
 *            espera 350 ms após a digitação, cancela a busca anterior, ↑ ↓ Enter Esc.
 * =====================================================================================
 */
import { useEffect, useId, useRef, useState } from 'react';
import { Loader2, Search } from 'lucide-react';
import { Place, formatPlace, searchPlaces } from '../api/geocoding';

interface CitySearchProps {
  disabled?: boolean;
  onSelect: (place: Place) => void;
}

export function CitySearch({ disabled = false, onSelect }: CitySearchProps) {
  const id = useId();
  const listId = `${id}-lista`;
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const ctrlRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const q = query.trim();
    setError('');
    if (q.length < 2) {
      ctrlRef.current?.abort();
      setResults([]);
      setLoading(false);
      return;
    }
    const timer = window.setTimeout(() => {
      ctrlRef.current?.abort();
      const ctrl = new AbortController();
      ctrlRef.current = ctrl;
      setLoading(true);
      searchPlaces(q, ctrl.signal)
        .then((r) => {
          if (ctrl.signal.aborted) return;
          setResults(r);
          setActive(r.length ? 0 : -1);
          setOpen(true);
        })
        .catch((e: unknown) => {
          if ((e as { name?: string })?.name === 'AbortError') return;
          setResults([]);
          setError('Não foi possível buscar cidades agora. Tente de novo ou use as coordenadas.');
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setLoading(false);
        });
    }, 350);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => () => ctrlRef.current?.abort(), []);

  const choose = (p: Place) => {
    onSelect(p);
    setQuery(formatPlace(p));
    setOpen(false);
    setResults([]);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' && results.length) {
      e.preventDefault();
      setOpen(true);
      setActive((a) => (a + 1) % results.length);
    } else if (e.key === 'ArrowUp' && results.length) {
      e.preventDefault();
      setActive((a) => (a <= 0 ? results.length - 1 : a - 1));
    } else if (e.key === 'Enter' && open && active >= 0 && results[active]) {
      e.preventDefault();
      choose(results[active]);
    } else if (e.key === 'Escape') {
      setOpen(false);
    }
  };

  const showList = open && query.trim().length >= 2 && !loading;

  return (
    <div className="relative">
      <label htmlFor={`${id}-busca`} className="block text-xs font-bold text-ink-muted mb-1">
        Buscar cidade (qualquer lugar do mundo)
      </label>
      <div className="relative">
        <Search className="w-4 h-4 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
        <input
          id={`${id}-busca`}
          type="text"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList && active >= 0 ? `${id}-op-${active}` : undefined}
          autoComplete="off"
          disabled={disabled}
          value={query}
          placeholder="Ex.: Itajaí, Lisboa, Mendoza"
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onKeyDown={onKeyDown}
          onBlur={() => window.setTimeout(() => setOpen(false), 150)}
          className="w-full pl-9 pr-9 py-2.5 rounded-xl border border-line bg-white text-sm text-ink focus:outline-none focus:ring-2 focus:ring-brand/40 disabled:opacity-50"
        />
        {loading && (
          <Loader2 className="w-4 h-4 text-ink-muted absolute right-3 top-1/2 -translate-y-1/2 animate-spin" aria-hidden="true" />
        )}
      </div>
      {showList && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Cidades encontradas"
          className="absolute z-20 mt-1 w-full max-h-72 overflow-auto rounded-xl border border-line bg-white shadow-lg py-1"
        >
          {results.length === 0 ? (
            <li className="px-3 py-2 text-sm text-ink-muted">Nenhuma cidade encontrada.</li>
          ) : (
            results.map((p, i) => (
              <li
                key={p.id}
                id={`${id}-op-${i}`}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => {
                  e.preventDefault();
                  choose(p);
                }}
                onMouseEnter={() => setActive(i)}
                className={`px-3 py-2 cursor-pointer text-sm ${i === active ? 'bg-brand-soft/60' : ''}`}
              >
                <span className="font-bold text-ink">{p.name}</span>
                <span className="text-ink-muted">{[p.region, p.country].filter(Boolean).length ? ` · ${[p.region, p.country].filter(Boolean).join(', ')}` : ''}</span>
              </li>
            ))
          )}
        </ul>
      )}
      {error && (
        <p role="status" className="mt-1 text-xs text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
