import React, { useEffect, useState } from 'react';
import { useCart } from '../context/CartContext';
import { useAuth } from '../context/AuthContext';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { CheckCircle, AlertTriangle, XCircle, ShieldCheck } from 'lucide-react';
import PaymentMethodSelect from '../components/PaymentMethodSelect';
import CreditCardDetails, { DEMO_CARD_NUMBERS, EMPTY_CARD_DETAILS } from '../components/CreditCardDetails';
import { formatRupees, itemsTotalINR } from '../currency';
import DirectUpiPayment from '../components/DirectUpiPayment';
import { openRazorpayCheckout } from '../razorpayCheckout';

const Checkout = () => {
  const { cart, clearCart, replaceCart } = useCart();
  const { token, user } = useAuth();
  const navigate = useNavigate();
  
  const [billing, setBilling] = useState('');
  const [selectedPayment, setPayment] = useState('credit_card');
  const [cardDetails, setCardDetails] = useState(EMPTY_CARD_DETAILS);
  const [device, setDevice] = useState('desktop');
  const [proofType, setProofType] = useState('aadhaar');
  const [proofFile, setProofFile] = useState(null);
  const [panFile, setPanFile] = useState(null);
  const [supportingProofType, setSupportingProofType] = useState('aadhaar');
  const [errorMessage, setErrorMessage] = useState('');
  const [status, setStatus] = useState(null); // 'submitting', 'success', 'review', 'blocked'
  const [checkoutAttemptId] = useState(() => crypto.randomUUID());
  const [upiMode, setUpiMode] = useState(null);
  const [paidMode, setPaidMode] = useState(null);
  const [directOrder, setDirectOrder] = useState(null);
  const [pendingMessage, setPendingMessage] = useState('');

  useEffect(() => {
    axios.get('http://localhost:5000/api/orders/payment-config', { headers: { Authorization: `Bearer ${token}` } })
      .then(response => setUpiMode(response.data.upi_mode))
      .catch(() => setUpiMode('unavailable'));
  }, [token]);

  const total = itemsTotalINR(cart);
  const cashOnDeliveryAvailable = total <= 5000;
  const payment = !cashOnDeliveryAvailable && selectedPayment === 'cash_on_delivery' ? 'credit_card' : selectedPayment;
  const usesAadhaar = proofType === 'aadhaar' || (proofType === 'pan' && supportingProofType === 'aadhaar');
  const address = billing.trim();

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!proofFile) {
      setErrorMessage('Upload your address proof before continuing.');
      return;
    }
    if (proofFile.size > 5 * 1024 * 1024) {
      setErrorMessage('Address proof must be 5 MB or smaller.');
      return;
    }
    if (proofType === 'pan' && (!panFile || panFile.size > 5 * 1024 * 1024)) {
      setErrorMessage('Upload a PAN card that is 5 MB or smaller.');
      return;
    }
    if (payment === 'credit_card' && !DEMO_CARD_NUMBERS.includes(cardDetails.number.replace(/[\s-]/g, ''))) {
      setErrorMessage('The credit card number is incorrect. Use one of the displayed demo cards.');
      return;
    }
    setErrorMessage('');
    setStatus('submitting');
    
    try {
      const form = new FormData();
      form.append('order', JSON.stringify({
        items: cart,
        payment_method: payment,
        checkout_attempt_id: checkoutAttemptId,
        ...(payment === 'credit_card' ? { credit_card: cardDetails } : {}),
        shipping_address: address,
        billing_address: address,
        address_proof_type: proofType,
        supporting_proof_type: supportingProofType,
        device_info: device,
        ip_address: '192.168.1.1'
      }));
      form.append('address_proof', proofFile);
      if (proofType === 'pan') form.append('pan_card', panFile);
      const res = await axios.post('http://localhost:5000/api/orders', form, {
        headers: { Authorization: `Bearer ${token}` }
      });
      
      const { risk_level, order, payment: gatewayPayment, payment_error } = res.data;
      setCardDetails(EMPTY_CARD_DETAILS);

      if (risk_level === 'Low' && order.gateway_provider === 'direct_upi') {
        setDirectOrder(order);
        clearCart();
        setStatus('direct_payment');
        return;
      }

      if (risk_level === 'Low' && order.gateway_provider === 'razorpay') {
        clearCart();
        setPaidMode(order.gateway_mode);
        if (order.payment_status === 'paid') {
          setStatus('success');
          return;
        }
        if (gatewayPayment) {
          const result = await openRazorpayCheckout(gatewayPayment, token, user);
          if (result.paid) {
            setStatus('success');
            return;
          }
          setPendingMessage(result.message);
        } else {
          setPendingMessage(payment_error || 'Payment is pending. Resume it from Order History.');
        }
        setStatus('payment_pending');
        return;
      }
      
      if (risk_level === 'Low') setStatus('success');
      else if (risk_level === 'Medium') setStatus('review');
      else setStatus('blocked');
      
      clearCart();
    } catch (err) {
      if (err.response?.status === 409 && Array.isArray(err.response.data?.items)) {
        replaceCart(err.response.data.items);
      }
      setErrorMessage(err.response?.data?.msg || 'Unable to process checkout. Please try again.');
      setStatus('error');
    }
  };

  if (status === 'direct_payment' && directOrder) {
    return (
      <div className="bg-white rounded-lg shadow p-5 text-center">
        <DirectUpiPayment order={directOrder} token={token} onSubmitted={setDirectOrder} />
        <button onClick={() => navigate('/history')} className="mt-4 text-blue-600 font-semibold hover:underline">View Order History</button>
      </div>
    );
  }

  if (status === 'success') {
    return (
      <div className="text-center py-12 bg-white rounded-lg shadow">
        <CheckCircle className="w-16 h-16 text-green-500 mx-auto mb-4" />
        <h2 className="text-2xl font-bold mb-2">Order Placed Successfully!</h2>
        <p className="text-gray-600 mb-6">{paidMode === 'test' ? 'Your Razorpay test payment was verified.' : paidMode === 'live' ? 'Your UPI payment was verified and captured.' : payment === 'cash_on_delivery' ? 'Your order was approved. Pay in cash when your order is delivered.' : 'Your transaction was approved instantly.'}</p>
        <button onClick={() => navigate('/')} className="text-blue-600 hover:underline">Return to Shop</button>
      </div>
    );
  }

  if (status === 'payment_pending') {
    return (
      <div className="text-center py-12 bg-white rounded-lg shadow border-t-4 border-amber-500">
        <AlertTriangle className="w-16 h-16 text-amber-500 mx-auto mb-4" />
        <h2 className="text-2xl font-bold mb-2">UPI Payment Pending</h2>
        <p className="text-gray-600 mb-6">{pendingMessage}</p>
        <button onClick={() => navigate('/history')} className="text-blue-600 font-semibold hover:underline">View Order History</button>
      </div>
    );
  }
  
  if (status === 'review') {
    return (
      <div className="text-center py-12 bg-white rounded-lg shadow border-t-4 border-yellow-500">
        <AlertTriangle className="w-16 h-16 text-yellow-500 mx-auto mb-4" />
        <h2 className="text-2xl font-bold mb-2">Order Under Review</h2>
        <p className="text-gray-600 mb-6">Our security system flagged this transaction for manual review. We will notify you once approved.</p>
        <button onClick={() => navigate('/')} className="text-blue-600 hover:underline">Return to Shop</button>
      </div>
    );
  }
  
  if (status === 'blocked') {
    return (
      <div className="text-center py-12 bg-white rounded-lg shadow border-t-4 border-red-500">
        <XCircle className="w-16 h-16 text-red-500 mx-auto mb-4" />
        <h2 className="text-2xl font-bold mb-2">Transaction Blocked</h2>
        <p className="text-gray-600 mb-6">This transaction was declined due to high fraud risk.</p>
        <button onClick={() => navigate('/')} className="text-blue-600 hover:underline">Return to Shop</button>
      </div>
    );
  }

  return (
    <div className="max-w-2xl mx-auto bg-white rounded-lg shadow p-8">
      <h1 className="text-2xl font-bold mb-6">Checkout</h1>
      <form onSubmit={handleSubmit}>
        <div className="mb-4">
          <label htmlFor="billing" className="block text-sm font-medium mb-1">Billing Address</label>
          <textarea id="billing" required rows={2} className="w-full border rounded p-2" value={billing} onChange={e => {
            setBilling(e.target.value);
            setErrorMessage('');
          }} aria-describedby="billing-format" />
          <p id="billing-format" className="mt-1 text-sm text-gray-600">
            Your order will be delivered to this address. {usesAadhaar && 'Include the village or city, full state name, and six-digit PIN code in any order. Separate address lines with commas or line breaks.'}
          </p>
        </div>
        <fieldset className="mb-6 rounded-lg border border-gray-200 bg-gray-50 p-4">
          <legend className="flex items-center gap-2 px-1 font-semibold text-gray-900">
            <ShieldCheck className="h-5 w-5 text-blue-600" /> Address Proof
          </legend>
          <p className="mb-3 text-sm text-gray-600">{usesAadhaar ? 'Your village or city, state, and PIN code must match the English details on your Aadhaar.' : 'Upload a document with your full shipping address printed in English. The address must match before payment can proceed.'}</p>
          <label htmlFor="proof-type" className="block text-sm font-medium mb-1">Document type</label>
          <select id="proof-type" className="w-full rounded border bg-white p-2 mb-2" value={proofType} onChange={e => setProofType(e.target.value)} disabled={status === 'submitting'}>
            <option value="aadhaar">Aadhaar (address side)</option>
            <option value="driving_licence">Driving Licence</option>
            <option value="passport">Passport</option>
            <option value="pan">PAN card (requires separate address proof)</option>
          </select>
          {proofType === 'pan' && (
            <>
              <label htmlFor="pan-proof" className="block text-sm font-medium mt-3 mb-1">Upload PAN card</label>
              <input id="pan-proof" type="file" accept=".jpg,.jpeg,.png,.pdf" required disabled={status === 'submitting'} onChange={e => setPanFile(e.target.files[0] || null)} className="block w-full rounded border bg-white p-2 text-sm file:mr-3 file:rounded file:border-0 file:bg-blue-50 file:px-3 file:py-1 file:font-semibold file:text-blue-700" />
              <p className="mt-2 text-xs text-gray-500">PAN cards require an accompanying document with your address.</p>
              <label htmlFor="supporting-proof-type" className="block text-sm font-medium mt-3 mb-1">Supporting address proof</label>
              <select id="supporting-proof-type" className="w-full rounded border bg-white p-2" value={supportingProofType} onChange={e => setSupportingProofType(e.target.value)} disabled={status === 'submitting'}>
                <option value="aadhaar">Aadhaar (address side)</option>
                <option value="driving_licence">Driving Licence</option>
                <option value="passport">Passport</option>
              </select>
            </>
          )}
          <label htmlFor="address-proof" className="block text-sm font-medium mt-3 mb-1">Upload address proof</label>
          <input id="address-proof" type="file" accept=".jpg,.jpeg,.png,.pdf" required disabled={status === 'submitting'} onChange={e => setProofFile(e.target.files[0] || null)} className="block w-full rounded border bg-white p-2 text-sm file:mr-3 file:rounded file:border-0 file:bg-blue-50 file:px-3 file:py-1 file:font-semibold file:text-blue-700" />
          <p className="mt-2 text-xs text-gray-500">JPG, PNG or PDF, up to 5 MB. Use a sample document or cover sensitive ID numbers for this demo.</p>
        </fieldset>
        <div className="mb-4">
          <label id="payment-method-label" htmlFor="payment-method" className="block text-sm font-medium mb-1">Payment Method</label>
          <PaymentMethodSelect value={payment} cashOnDeliveryAvailable={cashOnDeliveryAvailable} onChange={method => {
            setPayment(method);
            if (method !== 'credit_card') setCardDetails(EMPTY_CARD_DETAILS);
          }} />
          {payment === 'credit_card' && <CreditCardDetails details={cardDetails} onChange={setCardDetails} disabled={status === 'submitting'} />}
          {payment.startsWith('upi_') && (
            <p className="mt-2 text-sm text-gray-500">{upiMode === 'direct' ? 'Scan the merchant QR after address and fraud checks. Payment is confirmed by the admin.' : upiMode === 'live' ? 'Pay securely through Razorpay using your preferred UPI app.' : upiMode === 'test' ? 'Razorpay test mode. No real money will be transferred.' : upiMode === 'demo' ? 'Demo UPI payment. No money will be transferred.' : upiMode === 'unavailable' ? 'UPI payment gateway is unavailable.' : 'Checking UPI availability...'}</p>
          )}
          {payment === 'cash_on_delivery' && (
            <p className="mt-2 text-sm text-gray-600">Pay {formatRupees(total)} in cash when your order arrives.</p>
          )}
        </div>
        <div className="mb-6">
          <label className="block text-sm font-medium mb-1">Simulate Device (Change to trigger fraud rule)</label>
          <select className="w-full border rounded p-2" value={device} onChange={e => setDevice(e.target.value)}>
            <option value="desktop">Desktop</option>
            <option value="mobile">Mobile (New Device)</option>
            <option value="tablet">Tablet (New Device)</option>
          </select>
        </div>
        {errorMessage && <p role="alert" className="mb-4 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-700">{errorMessage}</p>}
        <button 
          disabled={status === 'submitting' || (payment.startsWith('upi_') && (upiMode === null || upiMode === 'unavailable'))}
          className="w-full bg-blue-600 text-white py-3 rounded font-bold hover:bg-blue-700 disabled:opacity-50"
        >
          {status === 'submitting' ? 'Verifying address and processing...' : payment === 'cash_on_delivery' ? `Place Order · ${formatRupees(total)}` : payment.startsWith('upi_') && upiMode === 'direct' ? `Continue to UPI · ${formatRupees(total)}` : `Pay ${formatRupees(total)}`}
        </button>
      </form>
    </div>
  );
};

export default Checkout;
