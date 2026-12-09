import { sessionEpoch } from '../stores/sessionState';
import axios from 'axios';
import { useAuthStore } from '../stores/authStore';

const API_URL = import.meta.env.VITE_API_URL || (
  typeof window !== 'undefined' && (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')
    ? '/api/v1'
    : 'https://twinpath-backend.onrender.com/api/v1'
);

export const apiClient = axios.create({
  baseURL: API_URL,
  withCredentials: true,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Add a request interceptor to inject the JWT
apiClient.interceptors.request.use(
  (config) => {
    (config as typeof config & { sessionEpoch: number }).sessionEpoch = sessionEpoch();
    const token = useAuthStore.getState().accessToken;
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Add a response interceptor to handle 401s (token expiration)
apiClient.interceptors.response.use(
  (response) => {
    if ((response.config as typeof response.config & { sessionEpoch: number }).sessionEpoch !== sessionEpoch()) {
      return Promise.reject(new Error("Session changed; response discarded"));
    }
    return response;
  },
  async (error) => {
    const originalRequest = error.config;
    if (!originalRequest || originalRequest.sessionEpoch !== sessionEpoch()) return Promise.reject(error);
    
    const isAuthRoute = originalRequest?.url?.startsWith('/auth/') && originalRequest.url !== '/auth/me';

    // If the error is 401 and we haven't retried yet and it's NOT an auth route
    if (error.response?.status === 401 && !originalRequest._retry && !isAuthRoute) {
      originalRequest._retry = true;
      
      try {
        // Attempt to refresh
        const current = useAuthStore.getState();
        if (!current.isAuthenticated) return Promise.reject(error);
        if (originalRequest.headers.Authorization === 'Bearer ' + current.accessToken) {
          await current.refresh();
        }
        // If successful, retry original request with new token
        if (originalRequest.sessionEpoch !== sessionEpoch()) return Promise.reject(error);
        const newToken = useAuthStore.getState().accessToken;
        if (!newToken) return Promise.reject(error);
        originalRequest.headers.Authorization = `Bearer ${newToken}`;
        return apiClient(originalRequest);
      } catch (refreshError) {

        return Promise.reject(refreshError);
      }
    }
    
    return Promise.reject(error);
  }
);
