import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { useAuth } from '../context/AuthContext';
import { Package, Copy } from 'lucide-react';
import { motion } from 'framer-motion';
import toast from 'react-hot-toast';
import { paymentMethodLabel } from '../paymentMethods';
import { formatINR, formatRupees } from '../currency';
import DirectUpiPayment, { directPaymentLabel } from '../components/DirectUpiPayment';
import { openRazorpayCheckout } from '../razorpayCheckout';

const OrderHistory = () => {
  const [orders, setOrders] = useState([]);
  const { token, user } = useAuth();
  const [busyOrder, setBusyOrder] = useState(null);

  const fetchOrders = useCallback(async () => {
      const res = await axios.get('http://localhost:5000/api/orders/history', {
        headers: { Authorization: `Bearer ${token}` }
      });
      setOrders(res.data);
  }, [token]);

  useEffect(() => { fetchOrders().catch(() => toast.error('Unable to load order history.')); }, [fetchOrders]);

  const continuePayment = async (order, checkOnly = false) => {
    setBusyOrder(order._id);
    try {
      const endpoint = checkOnly ? 'payment-status' : 'payment';
      const response = await axios.post(`http://localhost:5000/api/orders/${order._id}/${endpoint}`, {}, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (response.data.payment_status === 'paid' || response.data.order?.payment_status === 'paid') {
        toast.success('Payment verified.');
      } else if (!checkOnly && response.data.payment) {
        const result = await openRazorpayCheckout(response.data.payment, token, user);
        if (result.paid) toast.success('Payment verified.');
        else toast(result.message);
      } else {
        toast(response.data.payment_error || 'Payment is still pending.');
      }
      await fetchOrders();
    } catch (error) {
      toast.error(error.response?.data?.msg || 'Unable to check payment.');
    } finally {
      setBusyOrder(null);
    }
  };

  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text);
    toast.success("Transaction ID copied!", { icon: "📋" });
  };

  return (
    <motion.div 
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      className="max-w-4xl mx-auto"
    >
      <h1 className="text-3xl font-extrabold text-gray-900 mb-8 flex items-center gap-3">
        <Package className="w-8 h-8 text-blue-600" />
        Order History
      </h1>

      {orders.length === 0 ? (
        <div className="bg-white rounded-2xl shadow-sm p-12 text-center border border-gray-100">
          <p className="text-gray-500">You haven't placed any orders yet.</p>
        </div>
      ) : (
        <div className="space-y-6">
          {orders.map((order, index) => (
            <motion.div 
              initial={{ opacity: 0, x: -10 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: index * 0.1 }}
              key={order._id} 
              className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden"
            >
              <div className="bg-gray-50 px-6 py-4 border-b border-gray-100 flex flex-wrap justify-between items-center gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-sm font-semibold text-gray-700">Transaction ID:</span>
                    <span className="font-mono text-sm font-bold text-gray-900">{order.transaction_id || order._id}</span>
                    <button onClick={() => copyToClipboard(order.transaction_id || order._id)} className="text-gray-400 hover:text-blue-600 transition-colors">
                      <Copy className="w-4 h-4" />
                    </button>
                  </div>
                  <p className="text-xs text-gray-500">{new Date(order.created_at).toLocaleString()}</p>
                  <p className="text-xs text-gray-500 mt-1">{paymentMethodLabel(order.payment_method)}</p>
                  {order.payment_status === 'pending_on_delivery' && <p className="text-xs font-medium text-amber-700 mt-1">Payment due on delivery</p>}
                  {order.gateway_provider === 'direct_upi' && <p className="text-xs font-semibold text-purple-800 mt-1">{directPaymentLabel(order.payment_status)}{order.payment_reference ? ` · UTR ${order.payment_reference}` : ''}</p>}
                {order.gateway_provider === 'razorpay' && <p className={`text-xs font-medium mt-1 ${order.payment_status === 'paid' ? 'text-green-700' : 'text-amber-700'}`}>{order.gateway_mode === 'test' ? 'Razorpay test' : 'Razorpay UPI'} · {order.payment_status === 'paid' ? 'Payment verified' : order.payment_status === 'pending' ? 'Payment pending' : 'Payment not initiated'}</p>}
                  {order.card_verification?.address_status === 'matched' && <p className="text-xs font-medium text-green-700 mt-1">{order.card_verification.brand} ending in {order.card_verification.last4} · Billing address matched</p>}
                  {order.address_proof?.status === 'matched' && <p className="text-xs font-medium text-green-700 mt-1">Address proof matched</p>}
                </div>
                <div className="text-right">
                  <p className="text-sm text-gray-500 mb-1">Total Amount</p>
                  <p className="text-xl font-black text-blue-600">{order.amount_inr != null ? formatRupees(order.amount_inr) : formatINR(order.amount)}</p>
                </div>
              </div>
              
              <div className="p-6">
                <div className="flex justify-between items-center mb-4">
                  <h3 className="font-bold text-gray-800">Items Ordered</h3>
                  <span className={`px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wide
                    ${order.status === 'placed' ? 'bg-green-100 text-green-700' : 
                      order.status === 'blocked' ? 'bg-red-100 text-red-700' : 
                      'bg-orange-100 text-orange-700'}`}
                  >
                    {order.status.replace('_', ' ')}
                  </span>
                </div>
                
                <ul className="space-y-3">
                  {order.items.map((item, idx) => (
                    <li key={idx} className="flex justify-between items-center text-sm">
                      <span className="text-gray-700 font-medium">{item.quantity}x {item.name}</span>
                      <span className="text-gray-500 font-semibold">{item.price_inr != null ? formatRupees(item.price_inr * item.quantity) : formatINR(item.price * item.quantity)}</span>
                    </li>
                  ))}
                </ul>
                {order.gateway_provider === 'direct_upi' && ['pending', 'rejected'].includes(order.payment_status) && (
                  <DirectUpiPayment
                    order={order}
                    token={token}
                    onSubmitted={updated => setOrders(previous => previous.map(item => item._id === updated._id ? updated : item))}
                    onCancelled={id => {
                      setOrders(previous => previous.filter(item => item._id !== id));
                      toast.success('Payment cancelled.');
                    }}
                  />
                )}
                {order.gateway_provider === 'razorpay' && order.payment_status === 'pending' && (
                  <div className="mt-4 flex flex-wrap gap-2">
                    <button disabled={busyOrder !== null} onClick={() => continuePayment(order, true)} className="rounded-lg border border-blue-200 px-3 py-2 text-sm font-semibold text-blue-700 disabled:opacity-50">Check payment status</button>
                    {!order.gateway_authorization_pending && !order.gateway_review_required && <button disabled={busyOrder !== null} onClick={() => continuePayment(order)} className="rounded-lg bg-blue-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50">{busyOrder === order._id ? 'Checking...' : 'Resume UPI payment'}</button>}
                  </div>
                )}
              </div>
            </motion.div>
          ))}
        </div>
      )}
    </motion.div>
  );
};

export default OrderHistory;
