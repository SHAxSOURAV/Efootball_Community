import { create } from "zustand";

export type WalletModalTab = "history" | "topup" | "withdraw" | "terms";

interface WalletModalState {
  visible: boolean;
  initialTab: WalletModalTab;
  openNonce: number;
  openWallet: (tab?: WalletModalTab) => void;
  closeWallet: () => void;
}

export const useWalletModalStore = create<WalletModalState>((set) => ({
  visible: false,
  initialTab: "history",
  openNonce: 0,
  openWallet: (tab = "history") =>
    set((state) => ({
      visible: true,
      initialTab: tab,
      openNonce: state.openNonce + 1,
    })),
  closeWallet: () => set({ visible: false }),
}));
