import { useEffect } from 'react';
import { useTwinStore } from '../stores/twinStore';
import { USD_TO_INR_RATE, formatUsdAsInrLpa, formatUsdRangeAsInrLpa } from '../utils/currency';

function annualized(monthlyInr: number) {
  return '₹' + (monthlyInr * 12 / 100_000).toFixed(2) + ' LPA';
}

export default function SalaryPredictions() {
  const { salaryPredictions, fetchSalaryPredictions, isLoadingSalary, salaryError } = useTwinStore();
  useEffect(() => { void fetchSalaryPredictions(); }, [fetchSalaryPredictions]);

  return (
    <div className="animate-fade-in" style={{ display: 'grid', gap: '1.5rem' }}>
      <div>
        <h1>Salary estimates (INR ₹ LPA)</h1>
        <p style={{ color: 'var(--text-secondary)' }}>
          Indian survey figures describe occupation groups. The separate profile estimates use a currency conversion. {USD_TO_INR_RATE.provenanceNote} Source: {USD_TO_INR_RATE.source} ({USD_TO_INR_RATE.date}).
        </p>
        <button className="btn btn-secondary" disabled={isLoadingSalary} onClick={() => void fetchSalaryPredictions()}>
          {isLoadingSalary ? 'Loading estimates…' : 'Refresh estimates'}
        </button>
      </div>
      {salaryError && <p role="alert">{salaryError}</p>}
      {!isLoadingSalary && !salaryError && salaryPredictions.length === 0 && <p>No career estimates available.</p>}
      {!isLoadingSalary && salaryPredictions.map(pred => {
        const reference = pred.india_reference;
        const formattedMid = formatUsdAsInrLpa(pred.predicted_salary_mid);
        const formattedRange = formatUsdRangeAsInrLpa(pred.predicted_salary_low, pred.predicted_salary_high);
        const unavailable = pred.confidence === 'unavailable' || formattedMid === 'Salary unavailable';
        return (
          <article className="card" key={pred.career_id} style={{ padding: '1.5rem' }}>
            <h2>{pred.career_title}</h2>
            {reference ? (
              <section aria-label="Indian occupation benchmark">
                <h3>India · {reference.occupation}</h3>
                <p>{reference.proxy ? 'Indirect match · ' : ''}NCO {reference.nco} · {reference.sample_size.toLocaleString('en-IN')} observations</p>
                <p><strong>{annualized(reference.monthly_median_inr)} median</strong> · Middle 50% from {annualized(reference.monthly_p25_inr)} to {annualized(reference.monthly_p75_inr)}</p>
                <p>Annualized monthly earnings across experience levels. This group includes several roles.{' '}
                  <a href="https://microdata.gov.in/NADA/index.php/catalog/213" target="_blank" rel="noreferrer">MoSPI PLFS 2023–24</a>
                </p>
              </section>
            ) : <p>Indian occupation benchmark unavailable for this career.</p>}
            <h3>Illustrative USD conversion</h3>
            {unavailable ? <p>Salary data unavailable</p> : <>
              <p style={{ fontSize: '1.5rem', fontWeight: 700 }}>{formattedMid}</p>
              <p>
                Illustrative converted range: {formattedRange}
                <span style={{ color: 'var(--text-muted)', fontSize: '0.85rem', marginLeft: '0.5rem' }}>
                  (Rate: 1 USD = ₹{USD_TO_INR_RATE.ratePerUsd}, {USD_TO_INR_RATE.date})
                </span>
              </p>
              {pred.data_quality === 0 && <p>Insufficient profile evidence for a personalized estimate.</p>}
              <p>Profile evidence coverage: {Math.round(pred.data_quality * 100)}%. Estimate accuracy has not been calibrated.</p>
            </>}
            <p style={{ color: 'var(--text-secondary)' }}>{pred.explanation}</p>
          </article>
        );
      })}
    </div>
  );
}
