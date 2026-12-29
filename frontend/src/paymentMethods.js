const paymentMethods = {
  credit_card: 'Credit Card',
  paypal: 'PayPal',
  upi_phonepe: 'PhonePe (UPI)',
  upi_paytm: 'Paytm (UPI)',
  upi_googlepay: 'Google Pay (UPI)',
  cash_on_delivery: 'Cash on Delivery',
};

export const paymentMethodLabel = (method) => paymentMethods[method] || method || 'Unknown';
