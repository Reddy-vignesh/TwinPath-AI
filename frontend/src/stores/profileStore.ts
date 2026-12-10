import { onSessionReset, sessionCommit } from './sessionState';
import { create } from 'zustand';
import { apiClient } from '../api/client';

export interface SkillItem {
  id: string;
  skill: {
    id: string;
    name: string;
    category: string;
    description?: string | null;
  };
  proficiency_level: number;
  years_experience: number | null;
  is_primary: boolean;
  source: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProfileData {
  id: string;
  user_id: string;
  twin_completeness_score: number;
  date_of_birth: string | null;
  gender: string | null;
  location: string | null;
  bio: string | null;
  phone: string | null;
  linkedin_url: string | null;
  github_url: string | null;
  portfolio_url: string | null;
  resume_url: string | null;
  coding_profiles: { platform: string; url: string }[] | null;
  education_level: string | null;
  company_type: string | null;
  preferred_job_location: string | null;
  current_cgpa: number | null;
  highest_degree: string | null;
  current_major: string | null;
  current_university: string | null;
  graduation_year: number | null;
  career_goal_primary: string | null;
  career_goal_secondary: string | null;
  preferred_industry: string | null;
  willing_to_relocate: boolean | null;
  preferred_work_style: string | null;
  total_skills_count: number;
  total_projects_count: number;
  total_certifications_count: number;
}

export interface SkillCatalogItem {
  id: string;
  name: string;
  category: string;
  description?: string | null;
}

interface ProfileState {
  profile: ProfileData | null;
  skills: SkillItem[];
  skillCatalog: SkillCatalogItem[];
  isLoading: boolean;
  isSaving: boolean;
  isLoadingSkills: boolean;
  isLoadingCatalog: boolean;
  error: string | null;
  catalogError: string | null;

  fetchProfile: () => Promise<void>;
  updateProfile: (data: Partial<ProfileData>) => Promise<void>;
  fetchSkills: () => Promise<void>;
  fetchFullSkillCatalog: () => Promise<void>;
  searchSkillCatalog: (query: string) => Promise<void>;
  addSkill: (skillId: string, proficiencyLevel: number, yearsExperience?: number) => Promise<void>;
  removeSkill: (userSkillId: string) => Promise<void>;
  updateSkillProficiency: (userSkillId: string, proficiencyLevel: number) => Promise<void>;
  updateCompleteness: (score: number) => void;
}

const UUID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export const useProfileStore = create<ProfileState>((set) => ({
  profile: null,
  skills: [],
  skillCatalog: [],
  isLoading: false,
  isSaving: false,
  isLoadingSkills: false,
  isLoadingCatalog: false,
  error: null,
  catalogError: null,

  fetchProfile: async () => {
    const commit = sessionCommit(set);
    commit({ isLoading: true, error: null });
    try {
      const response = await apiClient.get('/profiles');
      commit({ profile: response.data.data, error: null });
    } catch (error: any) {
      if (error.response?.status === 404) {
        commit({ profile: null, error: null });
      } else {
        commit({ error: error.response?.data?.message || 'Failed to fetch profile' });
      }
    } finally {
      commit({ isLoading: false });
    }
  },

  updateProfile: async (data: Partial<ProfileData>) => {
    const commit = sessionCommit(set);
    commit({ isSaving: true, error: null });
    try {
      // Try PATCH first (update existing profile)
      const response = await apiClient.patch('/profiles', data);
      commit({ profile: response.data.data, error: null });
    } catch (error: any) {
      if (error.response?.status === 404) {
        // Profile doesn't exist yet — create it
        try {
          const createResp = await apiClient.post('/profiles', data);
          commit({ profile: createResp.data.data, error: null });
        } catch (createError: any) {
          commit({ error: createError.response?.data?.message || 'Failed to create profile' });
          throw createError;
        }
      } else {
        commit({ error: error.response?.data?.message || 'Failed to update profile' });
        throw error;
      }
    } finally {
      commit({ isSaving: false });
    }
  },

  fetchSkills: async () => {
    const commit = sessionCommit(set);
    commit({ isLoadingSkills: true });
    try {
      const response = await apiClient.get('/skills');
      commit({ skills: response.data.data });
    } catch (error: any) {
      console.error('Failed to fetch skills', error);
    } finally {
      commit({ isLoadingSkills: false });
    }
  },

  fetchFullSkillCatalog: async () => {
    const commit = sessionCommit(set);
    commit({ isLoadingCatalog: true, catalogError: null });
    try {
      const pageSize = 500;
      const merged = new Map<string, SkillCatalogItem>();
      let offset = 0;

      for (let page = 0; page < 20; page += 1) {
        const response = await apiClient.get('/skills/catalog', {
          params: { limit: pageSize, offset },
        });
        const batch: SkillCatalogItem[] = response.data.data ?? [];
        for (const item of batch) {
          merged.set(item.name.toLowerCase(), item);
        }
        if (batch.length < pageSize) {
          break;
        }
        offset += batch.length;
      }

      commit({ skillCatalog: Array.from(merged.values()), catalogError: null });
    } catch (error: any) {
      commit({
        catalogError: error.response?.data?.message || 'Unable to load skill catalog.',
      });
    } finally {
      commit({ isLoadingCatalog: false });
    }
  },

  searchSkillCatalog: async (query: string) => {
    const commit = sessionCommit(set);
    commit({ catalogError: null });
    try {
      const response = await apiClient.get('/skills/catalog', {
        params: { q: query, limit: 100 },
      });
      const fetched: SkillCatalogItem[] = response.data.data ?? [];
      commit((state) => {
        const merged = new Map<string, SkillCatalogItem>();
        for (const item of state.skillCatalog) {
          merged.set(item.name.toLowerCase(), item);
        }
        for (const item of fetched) {
          merged.set(item.name.toLowerCase(), item);
        }
        return { skillCatalog: Array.from(merged.values()), catalogError: null };
      });
    } catch (error: any) {
      commit({
        catalogError: error.response?.data?.message || 'Unable to search skill catalog.',
      });
    }
  },

  addSkill: async (skillId: string, proficiencyLevel: number, yearsExperience?: number) => {
    if (!UUID_REGEX.test(skillId)) {
      throw new Error('Invalid catalog skill identifier.');
    }
    const commit = sessionCommit(set);
    try {
      const response = await apiClient.post('/skills', {
        skill_id: skillId,
        proficiency_level: proficiencyLevel,
        years_experience: yearsExperience ?? null,
      });
      const newSkill: SkillItem = response.data.data;
      commit((state) => ({ skills: [...state.skills, newSkill] }));
    } catch (error: any) {
      throw new Error(error.response?.data?.message || 'Failed to add skill');
    }
  },

  removeSkill: async (userSkillId: string) => {
    const commit = sessionCommit(set);
    try {
      await apiClient.delete(`/skills/${userSkillId}`);
      commit((state) => ({ skills: state.skills.filter((s) => s.id !== userSkillId) }));
    } catch (error: any) {
      throw new Error(error.response?.data?.message || 'Failed to remove skill');
    }
  },

  updateSkillProficiency: async (userSkillId: string, proficiencyLevel: number) => {
    const commit = sessionCommit(set);
    try {
      const response = await apiClient.patch(`/skills/${userSkillId}`, {
        proficiency_level: proficiencyLevel,
      });
      const updated: SkillItem = response.data.data;
      commit((state) => ({
        skills: state.skills.map((s) => (s.id === userSkillId ? updated : s)),
      }));
    } catch (error: any) {
      throw new Error(error.response?.data?.message || 'Failed to update skill');
    }
  },

  updateCompleteness: (score: number) => {
    set((state) => ({
      profile: state.profile ? { ...state.profile, twin_completeness_score: score } : null,
    }));
  },
}));

onSessionReset(() => useProfileStore.setState(useProfileStore.getInitialState()));
