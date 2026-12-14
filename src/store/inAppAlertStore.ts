import { create } from "zustand";

export interface InAppAlertPayload {
  id: string;
  title: string;
  message: string;
  type: string;
  data?: Record<string, unknown>;
}

interface InAppAlertState {
  current: InAppAlertPayload | null;
  showAlert: (alert: InAppAlertPayload) => void;
  dismissAlert: () => void;
}

export const useInAppAlertStore = create<InAppAlertState>((set) => ({
  current: null,
  showAlert: (alert) => set({ current: alert }),
  dismissAlert: () => set({ current: null }),
}));
