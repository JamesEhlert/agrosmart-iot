/**
 * ARQUIVO: src/features/devices/model/deviceContext.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.90.0 (FE-REF-01, WEB-ARCH-01)
 * PROPÓSITO: O contexto da estação selecionada. Ficava em `app/providers/AppProviders.tsx`, e por
 *            isso o `useSelectedDevice` (camada `features/`) importava da camada `app/`. Aqui o
 *            contrato mora na própria feature; o `AppProviders` só o preenche. Nada mudou no
 *            comportamento.
 */
import { createContext } from 'react';
import type { DeviceModel } from './device.types';

export interface DeviceContextValue {
  userDeviceIds: string[];
  selectedDeviceId: string | null;
  selectedDevice: DeviceModel | null;
  isLoadingDevices: boolean;
  deviceLoadError: string | null;
  selectDevice: (deviceId: string) => void;
}

export const DeviceContext = createContext<DeviceContextValue>({
  userDeviceIds: [],
  selectedDeviceId: null,
  selectedDevice: null,
  isLoadingDevices: true,
  deviceLoadError: null,
  selectDevice: () => undefined,
});
