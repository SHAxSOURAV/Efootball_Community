import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { CoinBalancePill } from "@/components/wallet/CoinBalancePill";
import { WalletModal } from "@/components/wallet/WalletModal";
import { walletService } from "@/services/walletService";
import { useAuthStore } from "@/store/authStore";
import { useWalletModalStore } from "@/store/walletModalStore";
import { hapticLight } from "@/utils/haptics";

/**
 * Shared upper-right dual-currency (COIN & Sparks) balance pill mounted on the Auction and Giveaway tabs.
 */
export function WalletTopAction() {
  const openWallet = useWalletModalStore((s) => s.openWallet);

  const walletQuery = useQuery({
    queryKey: ["my-wallet"],
    queryFn: async () => (await walletService.getMyWallet()).data,
    staleTime: 15_000,
  });

  return (
    <CoinBalancePill
      coinBalance={walletQuery.data?.wallet?.coinBalance ?? 0}
      sparksBalance={walletQuery.data?.wallet?.sparksBalance ?? 0}
      loading={walletQuery.isLoading}
      onPress={() => {
        hapticLight();
        openWallet("history");
        void walletQuery.refetch();
      }}
    />
  );
}

/**
 * Single global WalletModal host so any screen or insufficient-balance sheet
 * can open the Wallet directly on the Top Up tab without duplicate Modals.
 */
export function WalletModalHost() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const visible = useWalletModalStore((s) => s.visible);
  const initialTab = useWalletModalStore((s) => s.initialTab);
  const openNonce = useWalletModalStore((s) => s.openNonce);
  const closeWallet = useWalletModalStore((s) => s.closeWallet);

  const walletQuery = useQuery({
    queryKey: ["my-wallet"],
    queryFn: async () => (await walletService.getMyWallet()).data,
    enabled: Boolean(accessToken),
    staleTime: 15_000,
  });

  useEffect(() => {
    if (visible && accessToken) {
      void walletQuery.refetch();
    }
  }, [visible, openNonce, accessToken]);

  return (
    <WalletModal
      visible={visible}
      initialTab={initialTab}
      openNonce={openNonce}
      data={walletQuery.data}
      loading={walletQuery.isLoading}
      refetching={walletQuery.isRefetching}
      onRefresh={() => {
        void walletQuery.refetch();
      }}
      onClose={closeWallet}
    />
  );
}
