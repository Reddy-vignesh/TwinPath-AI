import { useEffect } from 'react';
import { useTwinStore } from '../stores/twinStore';
import { USD_TO_INR_RATE, formatUsdAsInrLpa, formatUsdRangeAsInrLpa } from '../utils/currency';

export default function SalaryPredictions() {
  const { salaryPredictions, fetchSalaryPredictions, isLoadingSalary, salaryError } = useTwinStore();
  useEffect(() => { void fetchSalaryPredictions(); }, [fetchSalaryPredictions]);

  return (
    <div className="animate-fade-in" style={{ display: 'grid', gap: '1.5rem' }}>
      <div>
        <h1>Salary estimates (INR ₹ LPA)</h1>
        <p style={{ color: 'var(--text-secondary)' }}>
          {USD_TO_INR_RATE.provenanceNote} Source: {USD_TO_INR_RATE.source} ({USD_TO_INR_RATE.date}).
        </p>
        <button className="btn btn-secondary" disabled={isLoadingSalary} onClick={() => void fetchSalaryPredictions()}>
          {isLoadingSalary ? 'Loading estimates…' : 'Refresh estimates'}
        </button>
      </div>
      {salaryError && <p role="alert">{salaryError}</p>}
      {!isLoadingSalary && !salaryError && salaryPredictions.length === 0 && <p>No career estimates available.</p>}
      {!isLoadingSalary && salaryPredictions.map(pred => {
        const formattedMid = formatUsdAsInrLpa(pred.predicted_salary_mid);
        const formattedRange = formatUsdRangeAsInrLpa(pred.predicted_salary_low, pred.predicted_salary_high);
        const unavailable = pred.confidence === 'unavailable' || formattedMid === 'Salary unavailable';
        return (
          <article className="card" key={pred.career_id} style={{ padding: '1.5rem' }}>
            <h2>{pred.career_title}</h2>
            {unavailable ? <p>Salary data unavailable</p> : <>
              <p style={{ fontSize: '1.5rem', fontWeight: 700 }}>{formattedMid}</p>
              <p>
                Illustrative converted range: {formattedRange}
                <span style={{ color: 'var(--text-muted)', fontSize: '0.85rem', marginLeft: '0.5rem' }}>
                  (Rate: 1 USD = ₹{USD_TO_INR_RATE.ratePerUsd}, {USD_TO_INR_RATE.date})
                </span>
              </p>
              <p>Profile evidence coverage: {Math.round(pred.data_quality * 100)}%. Estimate accuracy has not been calibrated.</p>
            </>}
            <p style={{ color: 'var(--text-secondary)' }}>{pred.explanation}</p>
          </article>
        );
      })}
    </div>
  );
}
