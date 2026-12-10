/**
 * Centralized currency conversion and formatting helpers for TwinPath AI.
 *
 * Legacy career catalog and salary predictor outputs are denominated in annual USD.
 * User-facing salary displays convert USD to INR Lakhs Per Annum (LPA) using:
 *   INR LPA = (USD annual amount * INR per USD) / 100000
 */

export interface ExchangeRateMetadata {
  readonly ratePerUsd: number;
  readonly date: string;
  readonly source: string;
  readonly provenanceNote: string;
}

export const USD_TO_INR_RATE: ExchangeRateMetadata = {
  ratePerUsd: 92.97,
  date: '2026-12-04',
  source: 'Federal Reserve Statistical Release H.10 (India noon buying rate)',
  provenanceNote:
    'Converted to INR (₹ LPA) from uncalibrated U.S. USD catalog data at a fixed reference rate (1 USD = ₹92.97, 2026-12-04). Does not represent calibrated Indian domestic compensation.',
};

export function isValidPositiveNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0;
}

export function convertUsdAnnualToInrLpa(
  usdAnnual: number | null | undefined,
  ratePerUsd: number = USD_TO_INR_RATE.ratePerUsd
): number | null {
  if (!isValidPositiveNumber(usdAnnual) || !isValidPositiveNumber(ratePerUsd)) {
    return null;
  }
  return (usdAnnual * ratePerUsd) / 100000;
}

export function formatUsdAsInrLpa(
  usdAnnual: number | null | undefined,
  options?: {
    ratePerUsd?: number;
    unavailableText?: string;
  }
): string {
  const lpa = convertUsdAnnualToInrLpa(usdAnnual, options?.ratePerUsd);
  if (lpa === null) {
    return options?.unavailableText ?? 'Salary unavailable';
  }
  return `₹${lpa.toFixed(1)} LPA`;
}

export function formatUsdRangeAsInrLpa(
  lowUsd: number | null | undefined,
  highUsd: number | null | undefined,
  options?: {
    ratePerUsd?: number;
    unavailableText?: string;
  }
): string {
  const lowLpa = convertUsdAnnualToInrLpa(lowUsd, options?.ratePerUsd);
  const highLpa = convertUsdAnnualToInrLpa(highUsd, options?.ratePerUsd);
  if (lowLpa === null || highLpa === null || lowLpa > highLpa) {
    return options?.unavailableText ?? 'Salary unavailable';
  }
  return `₹${lowLpa.toFixed(1)} LPA – ₹${highLpa.toFixed(1)} LPA`;
}
