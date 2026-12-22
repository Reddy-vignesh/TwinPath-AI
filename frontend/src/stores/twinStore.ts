import { onSessionReset, sessionCommit } from './sessionState';
import { create } from 'zustand';
import { apiClient } from '../api/client';

export interface Recommendation {
  rank: number;
  career_id: string;
  similarity_score: number;
  ranking_score?: number;
  career: {
    title: string;
    category: string;
    description?: string;
    median_salary_usd?: number;
    market_demand?: string;
    growth_rate_percent?: number;
    automation_risk_percent?: number;
    salary_range_low?: number;
    salary_range_high?: number;
  };
  skill_gap?: {
    match_score?: number;
    required_met?: number;
    required_total?: number;
    gaps?: Array<{ 
      skill?: string; 
      name?: string; 
      required_level?: number; 
      preferred_level?: number; 
      current_level?: number; 
      priority?: string;
      gap?: number;
      is_required?: boolean;
      match_status?: string;
      requires_confirmation?: boolean;
      confirmation_sources?: string[];
      missing_components?: string[];
    }>;
    strengths?: Array<string | { skill?: string; name?: string; current_level?: number }>;
    priority_learning?: Array<{ skill?: string; name?: string; gap?: number }>;
    flagged_requirements?: Array<{
      skill?: string;
      canonical_skill?: string;
      entity_type?: string;
      reason?: string;
      excluded_from_scoring?: boolean;
    }>;
    scoring_notes?: string[];
  };
  explanation?: {
    top_reasons?: string[];
    feature_contributions?: Record<string, number>;
    suggestions_to_improve?: string[];
    confidence_level?: string;
  };
}

export interface SimulationImpact {
  careers_gained: number;
  careers_lost: number;
  careers_improved: number;
  careers_declined: number;
}

export interface SalaryPrediction {
  india_reference?: {
    nco: string;
    occupation: string;
    proxy: boolean;
    sample_size: number;
    monthly_p25_inr: number;
    monthly_median_inr: number;
    monthly_p75_inr: number;
  } | null;
  career_id: string;
  career_title: string;
  predicted_salary_low: number;
  predicted_salary_mid: number;
  predicted_salary_high: number;
  confidence: string;
  currency: string;
  period: string;
  explanation: string;
  data_quality: number;
  factors?: Record<string, number>;
}

interface TwinState {
  recommendations: Recommendation[];
  isLoadingRecs: boolean;
  recsError: string | null;

  simulatedRecommendations: Recommendation[] | null;
  simulationImpact: SimulationImpact | null;
  isLoadingSim: boolean;
  lastSimulationResult: any | null;

  salaryPredictions: SalaryPrediction[];
  isLoadingSalary: boolean;
  salaryError: string | null;

  fetchRecommendations: () => Promise<void>;
  runSimulation: (mutations: any[]) => Promise<any>;
  fetchSalaryPredictions: (careerIds?: string[]) => Promise<void>;
  clearSimulation: () => void;
}

export const useTwinStore = create<TwinState>((set, get) => ({
  recommendations: [],
  isLoadingRecs: false,
  recsError: null,

  simulatedRecommendations: null,
  simulationImpact: null,
  isLoadingSim: false,
  lastSimulationResult: null,

  salaryPredictions: [],
  isLoadingSalary: false,
  salaryError: null,

  fetchRecommendations: async () => {
    const commit = sessionCommit(set);
    if (get().isLoadingRecs) return;
    commit({ isLoadingRecs: true, recsError: null });
    try {
      const response = await apiClient.post('/recommendations', {
        top_k: 10,
        include_explanation: true,
        include_skill_gap: true,
      });
      const recs = response.data?.data?.recommendations ?? [];
      commit({ recommendations: recs, recsError: null });
    } catch (error: any) {
      console.error('Failed to fetch recommendations', error);
      const msg = error?.response?.data?.message || error?.response?.data?.detail || error?.message || 'Error generating recommendations';
      commit({ recommendations: [], recsError: String(msg) });
    } finally {
      commit({ isLoadingRecs: false });
    }
  },

  runSimulation: async (mutations: any[]) => {
    const commit = sessionCommit(set);
    commit({ isLoadingSim: true, lastSimulationResult: null, simulatedRecommendations: null, simulationImpact: null });
    try {
      const response = await apiClient.post('/simulations', { mutations, top_k: 10 });
      const result = response.data.data;
      const rawSimCareers = result.simulated?.recommendations ?? [];
      const simulated = rawSimCareers.map((c: any) => ({
        ...c,
        career: { title: c.title, category: c.category ?? '', ...c.career },
      }));
      const impact = result.impact?.summary ?? null;

      commit({
        simulatedRecommendations: simulated,
        simulationImpact: impact,
        lastSimulationResult: result,
      });

      return result;

    } catch (error) {
      console.error('Failed to run simulation', error);
      return null;
    } finally {
      commit({ isLoadingSim: false });
    }
  },

  fetchSalaryPredictions: async (careerIds?: string[]) => {
    const commit = sessionCommit(set);
    commit({ isLoadingSalary: true, salaryError: null });
    try {
      const body = careerIds && careerIds.length > 0 ? { career_ids: careerIds } : {};
      const response = await apiClient.post('/salary-predictions', body);
      commit({ salaryPredictions: response.data.data.predictions ?? [] });
    } catch (error) {
      console.error('Failed to fetch salary predictions', error);
      commit({ salaryPredictions: [], salaryError: 'Unable to load salary estimates. Please retry.' });
    } finally {
      commit({ isLoadingSalary: false });
    }
  },

  clearSimulation: () => {
    set({ simulatedRecommendations: null, simulationImpact: null, lastSimulationResult: null });
  },
}));

onSessionReset(() => useTwinStore.setState(useTwinStore.getInitialState()));
