import { useEffect } from 'react';
import { useTwinStore } from '../stores/twinStore';

const money = (value: number) => new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', maximumFractionDigits: 0,
}).format(value);

export default function SalaryPredictions() {
  const { salaryPredictions, fetchSalaryPredictions, isLoadingSalary, salaryError } = useTwinStore();
  useEffect(() => { void fetchSalaryPredictions(); }, [fetchSalaryPredictions]);

  return (
    <div className="animate-fade-in" style={{ display: 'grid', gap: '1.5rem' }}>
      <div>
        <h1>Salary estimates (USD / year)</h1>
        <p style={{ color: 'var(--text-secondary)' }}>
          Illustrative estimates from catalog salaries and your profile. These are uncalibrated,
          with no live market or location adjustment. They do not represent Indian CTC or a five-year forecast.
        </p>
        <button className="btn btn-secondary" disabled={isLoadingSalary} onClick={() => void fetchSalaryPredictions()}>
          {isLoadingSalary ? 'Loading estimates…' : 'Refresh estimates'}
        </button>
      </div>
      {salaryError && <p role="alert">{salaryError}</p>}
      {!isLoadingSalary && !salaryError && salaryPredictions.length === 0 && <p>No career estimates available.</p>}
      {!isLoadingSalary && salaryPredictions.map(pred => (
        <article className="card" key={pred.career_id} style={{ padding: '1.5rem' }}>
          <h2>{pred.career_title}</h2>
          {pred.confidence === 'unavailable' ? <p>Salary data unavailable</p> : <>
            <p style={{ fontSize: '1.5rem', fontWeight: 700 }}>{money(pred.predicted_salary_mid)} USD / year</p>
            <p>Illustrative range: {money(pred.predicted_salary_low)} – {money(pred.predicted_salary_high)} USD / year</p>
            <p>Profile evidence coverage: {Math.round(pred.data_quality * 100)}%. Estimate accuracy has not been calibrated.</p>
          </>}
          <p style={{ color: 'var(--text-secondary)' }}>{pred.explanation}</p>
        </article>
      ))}
    </div>
  );
}
