import { create } from "zustand";

interface UpdateModalState {
  manualOpen: boolean;
  dismissedVersionCode: number | null;
  openManual: () => void;
  closeManual: () => void;
  dismissVersion: (versionCode: number) => void;
}

export const useUpdateStore = create<UpdateModalState>((set) => ({
  manualOpen: false,
  dismissedVersionCode: null,
  openManual: () => set({ manualOpen: true }),
  closeManual: () => set({ manualOpen: false }),
  dismissVersion: (versionCode) =>
    set({ dismissedVersionCode: versionCode, manualOpen: false }),
}));
