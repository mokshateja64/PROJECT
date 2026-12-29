// Fixed demo conversion rate, matching the backend COD eligibility calculation.
export const USD_TO_INR = 92.4;

const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export const convertToINR = (usdAmount) => Math.round(Math.round(usdAmount * 100) * USD_TO_INR) / 100;

export const formatRupees = (inrAmount) => inrFormatter.format(inrAmount);

export const formatINR = (usdAmount) => formatRupees(convertToINR(usdAmount));

export const itemPriceINR = (item) => item.price_inr ?? convertToINR(item.price);

export const itemsTotalINR = (items) => items.reduce(
  (sum, item) => sum + Math.round(itemPriceINR(item) * 100) * item.quantity, 0,
) / 100;
