import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api, clearCsrfToken, setUnauthorizedHandler } from '../api';

const AuthContext = createContext(null);

export function AuthProvider({ children, onSessionExpired }) {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser((prev) => {
        if (prev && onSessionExpired) {
          onSessionExpired();
        }
        return null;
      });
    });
    return () => setUnauthorizedHandler(null);
  }, [onSessionExpired]);

  const refreshUser = useCallback(async () => {
    try {
      const data = await api.me();
      setUser(data.user || null);
      if (data.user) {
        await api.fetchCsrfToken().catch(() => null);
      }
      return data.user || null;
    } catch (_err) {
      clearCsrfToken();
      setUser(null);
      return null;
    } finally {
      setAuthLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const login = async (email, password) => {
    const data = await api.login({ email, password });
    setUser(data.user);
    return data.user;
  };

  const register = async ({ full_name, email, password, confirm_password }) => {
    const data = await api.register({ full_name, email, password, confirm_password });
    setUser(data.user);
    return data.user;
  };

  const logout = async () => {
    try {
      await api.logout();
    } finally {
      clearCsrfToken();
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, authLoading, login, register, signup: register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
