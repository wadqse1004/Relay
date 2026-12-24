import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { getMeApi, loginApi } from "../api/auth";
import {
  clearAccessToken,
  getAccessToken,
  registerUnauthorizedHandler,
  setAccessToken,
} from "../api/client";
import { disconnectNotificationSocket } from "../api/socket";
import { AuthContext } from "./AuthContext";
import type { AuthUser } from "../types/auth";

type AuthProviderProps = {
  children: ReactNode;
};

export default function AuthProvider({ children }: AuthProviderProps) {
  const [accessToken, setAccessTokenState] = useState<string | null>(() =>
    getAccessToken()
  );
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(() =>
    Boolean(getAccessToken())
  );

  const clearAuthState = useCallback(() => {
    disconnectNotificationSocket();
    clearAccessToken();
    setAccessTokenState(null);
    setUser(null);
  }, []);

  const refreshUser = useCallback(async (): Promise<AuthUser | null> => {
    const token = getAccessToken();
    if (!token) {
      clearAuthState();
      return null;
    }

    try {
      const me = await getMeApi();
      setAccessTokenState(token);
      setUser(me);
      return me;
    } catch {
      clearAuthState();
      return null;
    }
  }, [clearAuthState]);

  useEffect(() => {
    const unregister = registerUnauthorizedHandler(clearAuthState);
    return unregister;
  }, [clearAuthState]);

  useEffect(() => {
    let cancelled = false;
    const initialToken = getAccessToken();

    if (!initialToken) {
      return;
    }

    const initializeAuth = async () => {
      try {
        const me = await getMeApi();
        if (!cancelled) {
          setAccessTokenState(initialToken);
          setUser(me);
        }
      } catch {
        if (!cancelled) {
          clearAuthState();
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    void initializeAuth();

    return () => {
      cancelled = true;
    };
  }, [clearAuthState]);

  const login = useCallback(
    async (email: string, password: string): Promise<AuthUser> => {
      disconnectNotificationSocket();
      const tokenResponse = await loginApi({ email, password });

      setAccessToken(tokenResponse.access_token);

      try {
        const me = await getMeApi();
        setAccessTokenState(tokenResponse.access_token);
        setUser(me);
        setIsLoading(false);
        return me;
      } catch (error) {
        clearAuthState();
        throw error;
      }
    },
    [clearAuthState]
  );

  const logout = useCallback(() => {
    clearAuthState();
    setIsLoading(false);
  }, [clearAuthState]);

  const value = useMemo(
    () => ({
      user,
      accessToken,
      isAuthenticated: Boolean(user && accessToken),
      isLoading,
      login,
      logout,
      refreshUser,
    }),
    [user, accessToken, isLoading, login, logout, refreshUser]
  );

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}
