import { resetSessionData, sessionEpoch } from './sessionState';
import { create } from 'zustand';

import { apiClient } from '../api/client';

interface User {
  id: string;
  email: string;
  firstName: string;
  lastName: string;
  role: string;
}

interface AuthState {
  user: User | null;
  accessToken: string | null;

  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;

  // Actions
  setCredentials: (user: User | null, accessToken: string) => void;
  logout: () => void;
  refresh: () => Promise<void>;
  fetchUser: () => Promise<void>;
  deleteAccount: () => Promise<void>;
}

// Helper: map snake_case user data from backend to camelCase
function mapUser(data: any): User {
  return {
    id: data.id,
    email: data.email,
    firstName: data.first_name ?? data.firstName ?? '',
    lastName: data.last_name ?? data.lastName ?? '',
    role: data.role,
  };
}

// Remove credentials persisted by earlier versions.
localStorage.removeItem('auth-storage');
let pending: Promise<void> | null = null;
let generation = 0;

export const useAuthStore = create<AuthState>()((set, get) => ({
      user: null,
      accessToken: null,

      isAuthenticated: false,
      isLoading: false,
      error: null,

      setCredentials: (user, accessToken) => {
        generation++;
        resetSessionData();
        set({ user: user ? mapUser(user) : null, accessToken, isAuthenticated: true, error: null });
      },

      logout: () => {
        generation++;
        resetSessionData();
        set({ user: null, accessToken: null, isAuthenticated: false, error: null });
        void apiClient.post('/auth/logout').catch(() => {
          set({ error: 'Unable to end the server session. Please retry logout.' });
        });
      },

      deleteAccount: async () => {
        set({ isLoading: true });
        try {
          await apiClient.delete('/auth/me');
          generation++;
          resetSessionData();
          set({ user: null, accessToken: null, isAuthenticated: false, error: null });
        } catch (error: any) {
          let msg = 'Failed to delete account';
          if (error.response?.data) {
            const data = error.response.data;
            if (data.message) {
              msg = data.message;
            } else if (data.detail) {
              if (Array.isArray(data.detail)) {
                msg = data.detail.map((d: any) => d.msg).join(', ');
              } else {
                msg = data.detail;
              }
            }
          }
          set({ error: msg });
          throw new Error(msg);
        } finally {
          set({ isLoading: false });
        }
      },

      refresh: () => {
        if (pending) return pending;
        const current = generation;
        const rotate = async () => {
          const response = await apiClient.post('/auth/refresh');
          if (current !== generation) return;
          const { access_token, user } = response.data.data;
          if (get().user?.id !== user.id) resetSessionData();
          set({ accessToken: access_token, user: mapUser(user), isAuthenticated: true });
        };
        // Serialize cookie rotation across tabs and concurrent API requests.
        pending = (navigator.locks ? navigator.locks.request('twinpath-refresh', rotate) : rotate())
          .catch(error => {
            if (current === generation) { resetSessionData(); set({ user: null, accessToken: null, isAuthenticated: false }); }
            throw error;
          })
          .finally(() => { pending = null; });
        return pending;
      },

      fetchUser: async () => {
        if (!get().accessToken) return;

        const started = sessionEpoch();
        set({ isLoading: true });
        try {
          const response = await apiClient.get('/auth/me');
          if (started !== sessionEpoch()) return;
          const user = mapUser(response.data.data);
          set({ user, isAuthenticated: true, error: null });
        } catch (error: any) {
          if (started === sessionEpoch()) set({ error: error.response?.data?.message || 'Failed to fetch user' });
        } finally {
          if (started === sessionEpoch()) set({ isLoading: false });
        }
      },
    }));
