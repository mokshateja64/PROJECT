import React, { useState } from 'react';
import axios from 'axios';
import { formatRupees } from '../currency';

export const directPaymentLabel = status => ({
  pending: 'Awaiting payment', submitted: 'Awaiting admin verification',
  paid: 'Payment verified', rejected: 'Reference rejected', not_initiated: 'Payment not initiated'
}[status] || status);

export default function DirectUpiPayment({ order, token, onSubmitted }) {
  const qrUrl = import.meta.env.VITE_MERCHANT_UPI_QR_URL;
  const [reference, setReference] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const submit = async event => {
    event.preventDefault();
    if (!/^[0-9]{12}$/.test(reference)) return;
    setBusy(true);
    setError('');
    try {
      const response = await axios.post(`http://localhost:5000/api/orders/${order._id}/upi-reference`,
        { reference }, { headers: { Authorization: `Bearer ${token}` } });
      onSubmitted(response.data);
    } catch (err) {
      setError(err.response?.data?.msg || 'Unable to submit the reference. Try again.');
    } finally {
      setBusy(false);
    }
  };

  if (!['pending', 'rejected'].includes(order.payment_status) || order.status !== 'payment_pending') {
    return <p className="mt-4 rounded bg-gray-50 p-3 text-sm font-semibold">{directPaymentLabel(order.payment_status)}</p>;
  }

  return (
    <section className="mx-auto mt-4 max-w-md rounded-xl border border-purple-200 bg-white p-5 text-center">
      <h2 className="text-xl font-bold text-gray-900">Scan &amp; Pay</h2>
      <p className="mt-2 text-2xl font-bold text-purple-800">{formatRupees(order.amount_inr)}</p>
      {qrUrl ? (
        <>
          <p className="mt-2 text-sm text-gray-600">Scan using your UPI app, confirm the merchant, and enter the exact order amount.</p>
          <img src={qrUrl} alt="Merchant UPI payment QR" className="mx-auto mt-4 w-full max-w-xs rounded border" />
        </>
      ) : (
        <p className="mt-2 text-sm text-gray-600">Scan &amp; Pay is unavailable until the merchant configures a payment QR.</p>
      )}
      <p className="mt-3 text-sm text-gray-600">{order.payment_status === 'rejected' ? 'Your reference was rejected. Check the original payment and submit the correct reference. Do not pay again if you already paid.' : 'After paying, enter the 12-digit UPI reference number from your payment receipt.'}</p>
      <form onSubmit={submit} className="mt-4 text-left">
        <label className="block text-sm font-semibold" htmlFor={`upi-ref-${order._id}`}>UPI transaction reference (UTR)</label>
        <input id={`upi-ref-${order._id}`} className="mt-1 w-full rounded border p-2" inputMode="numeric" pattern="[0-9]{12}" maxLength={12} required value={reference} onChange={e => setReference(e.target.value.replace(/[^0-9]/g, ''))} placeholder="12-digit reference" />
        {error && <p role="alert" className="mt-2 text-sm text-red-600">{error}</p>}
        <button disabled={busy} className="mt-3 w-full rounded bg-purple-700 py-2 font-semibold text-white disabled:opacity-50">{busy ? 'Submitting...' : 'Submit payment reference'}</button>
      </form>
      <p className="mt-3 text-xs text-gray-500">Your order will be placed after the admin confirms the received payment.</p>
    </section>
  );
}
