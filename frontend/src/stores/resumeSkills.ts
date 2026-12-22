import { apiClient } from '../api/client';
import { sessionEpoch } from './sessionState';

type ResumeSkill = { skill_id: string; name: string; level: string };

export async function saveResumeSkills(toAdd: ResumeSkill[]) {
  const epoch = sessionEpoch();
  const succeededIds: string[] = [];
  const failedNames: string[] = [];
  for (const sk of toAdd) {
    try {
      await apiClient.post('/skills', {
        skill_id: sk.skill_id,
        proficiency_level: Number(sk.level),
        source: 'Resume mention; self-assessed',
      });
      succeededIds.push(sk.skill_id);
    } catch {
      failedNames.push(sk.name);
    }
    if (sessionEpoch() !== epoch) return null;
  }
  return { succeededIds, failedNames };
}
