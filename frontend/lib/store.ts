"use client";

import { create } from "zustand";
import { api, clearTokens, getAccessToken, setTokens, User } from "./api";

interface AuthState {
  user: User | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string) => Promise<void>;
  loadUser: () => Promise<void>;
  logout: () => void;
}

export const useAuth = create<AuthState>((set) => ({
  user: null,
  ready: false,
  login: async (email, password) => {
    const tokens = await api.login(email, password);
    setTokens(tokens.access_token, tokens.refresh_token);
    const user = await api.me();
    set({ user, ready: true });
  },
  register: async (email, password, fullName) => {
    await api.register(email, password, fullName);
    const tokens = await api.login(email, password);
    setTokens(tokens.access_token, tokens.refresh_token);
    const user = await api.me();
    set({ user, ready: true });
  },
  loadUser: async () => {
    if (!getAccessToken()) {
      set({ ready: true });
      return;
    }
    try {
      const user = await api.me();
      set({ user, ready: true });
    } catch {
      clearTokens();
      set({ user: null, ready: true });
    }
  },
  logout: () => {
    clearTokens();
    set({ user: null });
  },
}));
