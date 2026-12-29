import React, { useRef, useState } from 'react';
import axios from 'axios';
import { formatRupees } from '../currency';

export const directPaymentLabel = status => ({
  pending: 'Awaiting payment', submitted: 'Awaiting admin verification',
  paid: 'Payment verified', rejected: 'Reference rejected', not_initiated: 'Payment not initiated',
  cancelled: 'Payment cancelled',
}[status] || status);

export default function DirectUpiPayment({ order, token, onSubmitted, onCancelled }) {
  const qrUrl = import.meta.env.VITE_MERCHANT_UPI_QR_URL;
  const [reference, setReference] = useState('');
  const [busy, setBusy] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState('');
  const [cancelError, setCancelError] = useState('');
  const cancelDialog = useRef(null);
  const canCancel = onCancelled && order.payment_status === 'pending' && !order.payment_reference;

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

  const cancel = async () => {
    setCancelling(true);
    setCancelError('');
    try {
      await axios.post(`http://localhost:5000/api/orders/${order._id}/cancel-payment`, null,
        { headers: { Authorization: `Bearer ${token}` } });
      cancelDialog.current?.close();
      onCancelled(order._id);
    } catch (err) {
      setCancelError(err.response?.data?.msg || 'Unable to cancel the payment. Try again.');
    } finally {
      setCancelling(false);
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
        <button disabled={busy || cancelling} className="mt-3 w-full rounded bg-purple-700 py-2 font-semibold text-white disabled:opacity-50">{busy ? 'Submitting...' : 'Submit payment reference'}</button>
      </form>
      <p className="mt-3 text-xs text-gray-500">Your order will be placed after the admin confirms the received payment.</p>
      {canCancel && (
        <>
          <button type="button" onClick={() => { setCancelError(''); cancelDialog.current.showModal(); }} disabled={busy || cancelling} className="mt-4 rounded-lg border border-red-200 px-3 py-2 text-sm font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50">
            Cancel payment
          </button>
          <dialog
            ref={cancelDialog}
            aria-labelledby={`cancel-title-${order._id}`}
            aria-describedby={`cancel-description-${order._id}`}
            onCancel={event => { if (cancelling) event.preventDefault(); }}
            className="m-auto w-[calc(100%-2rem)] max-w-sm rounded-2xl border border-gray-200 bg-white p-6 text-left text-gray-900 shadow-xl backdrop:bg-gray-900/50"
          >
            <h2 id={`cancel-title-${order._id}`} className="text-lg font-bold">Cancel payment</h2>
            <p id={`cancel-description-${order._id}`} className="mt-2 text-sm text-gray-700">Your order will be removed from history and the payment will be cancelled.</p>
            <p className="mt-2 text-sm text-gray-600">If you already paid, keep the order and submit your UPI reference.</p>
            {cancelError && <p role="alert" className="mt-3 text-sm text-red-700">{cancelError}</p>}
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <button type="button" autoFocus onClick={() => cancelDialog.current.close()} disabled={cancelling} className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-semibold hover:bg-gray-50 disabled:opacity-50">Keep order</button>
              <button type="button" onClick={cancel} disabled={cancelling} className="rounded-lg bg-red-700 px-3 py-2 text-sm font-semibold text-white hover:bg-red-800 disabled:opacity-50">
                {cancelling ? 'Cancelling…' : 'Cancel payment'}
              </button>
            </div>
          </dialog>
        </>
      )}
    </section>
  );
}
