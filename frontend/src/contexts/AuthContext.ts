import { createContext } from "react";

import type { AuthUser } from "../types/auth";

export type AuthContextType = {
  user: AuthUser | null;
  accessToken: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<AuthUser>;
  logout: () => void;
  refreshUser: () => Promise<AuthUser | null>;
};

export const AuthContext = createContext<AuthContextType | null>(null);
