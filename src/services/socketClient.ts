import { AppStateStatus } from "react-native";
import { io, Socket } from "socket.io-client";
import {
  refreshAccessToken,
  registerSessionInvalidatedHandler,
} from "@/services/tokenRefresh";
import { useAuthStore } from "@/store/authStore";

const SOCKET_URL =
  process.env.EXPO_PUBLIC_SOCKET_URL ||
  process.env.EXPO_PUBLIC_API_URL?.replace(/\/api\/v1\/?$/, "") ||
  "http://localhost:8001";

const HEARTBEAT_INTERVAL_MS = 25_000;
const BACKGROUND_DISCONNECT_DELAY_MS = 8_000;

let socketInstance: Socket | null = null;
let heartbeatTimer: ReturnType<typeof setInterval> | null = null;
let backgroundTimer: ReturnType<typeof setTimeout> | null = null;
let currentAppState: AppStateStatus = "active";
let refreshingAuth = false;

function stopHeartbeat(): void {
  if (heartbeatTimer) {
    clearInterval(heartbeatTimer);
    heartbeatTimer = null;
  }
}

function startHeartbeat(): void {
  stopHeartbeat();
  heartbeatTimer = setInterval(() => {
    if (
      socketInstance &&
      socketInstance.connected &&
      currentAppState === "active"
    ) {
      socketInstance.emit("presence-ping");
    }
  }, HEARTBEAT_INTERVAL_MS);
}

function clearBackgroundTimer(): void {
  if (backgroundTimer) {
    clearTimeout(backgroundTimer);
    backgroundTimer = null;
  }
}

export function getChatSocket(): Socket | null {
  const token = useAuthStore.getState().accessToken;
  if (!token) {
    disconnectChatSocket();
    return null;
  }

  if (socketInstance) {
    if (!socketInstance.connected && currentAppState === "active") {
      socketInstance.connect();
    }
    return socketInstance;
  }

  socketInstance = io(SOCKET_URL, {
    auth: (cb) => {
      cb({ token: useAuthStore.getState().accessToken ?? "" });
    },
    transports: ["websocket", "polling"],
    reconnection: true,
    reconnectionAttempts: Infinity,
    reconnectionDelay: 1000,
    reconnectionDelayMax: 10000,
  });

  socketInstance.on("connect", () => {
    startHeartbeat();
    socketInstance?.emit("presence-ping");
  });

  socketInstance.on("disconnect", () => {
    stopHeartbeat();
  });

  socketInstance.on("connect_error", () => {
    // If server refused connection (e.g. expired 15m JWT), socket.active is false
    // and Socket.IO stops auto-reconnecting until we refresh and reconnect manually.
    if (socketInstance && !socketInstance.active && !refreshingAuth) {
      refreshingAuth = true;
      void refreshAccessToken()
        .then((nextToken) => {
          if (
            nextToken &&
            socketInstance &&
            !socketInstance.connected &&
            currentAppState === "active"
          ) {
            socketInstance.connect();
          }
        })
        .finally(() => {
          refreshingAuth = false;
        });
    }
  });

  return socketInstance;
}

export function handleSocketAppState(nextState: AppStateStatus): void {
  currentAppState = nextState;

  if (nextState === "active") {
    clearBackgroundTimer();
    const token = useAuthStore.getState().accessToken;
    if (!token) return;
    const sock = getChatSocket();
    if (sock) {
      if (!sock.connected) {
        sock.connect();
      } else {
        sock.emit("presence-ping");
        startHeartbeat();
      }
    }
    return;
  }

  if (nextState === "background") {
    clearBackgroundTimer();
    stopHeartbeat();
    backgroundTimer = setTimeout(() => {
      if (currentAppState === "background" && socketInstance?.connected) {
        socketInstance.disconnect();
      }
    }, BACKGROUND_DISCONNECT_DELAY_MS);
  }
}

export function disconnectChatSocket(): void {
  clearBackgroundTimer();
  stopHeartbeat();
  if (socketInstance) {
    socketInstance.removeAllListeners();
    socketInstance.disconnect();
    socketInstance = null;
  }
}

registerSessionInvalidatedHandler("chat-socket", disconnectChatSocket);
