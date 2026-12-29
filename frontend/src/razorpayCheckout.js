import axios from 'axios';

let checkoutScript;

function loadCheckout() {
  if (window.Razorpay) return Promise.resolve();
  if (!checkoutScript) {
    checkoutScript = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://checkout.razorpay.com/v1/checkout.js';
      script.onload = () => window.Razorpay ? resolve() : reject(new Error('Razorpay checkout could not load.'));
      script.onerror = () => {
        script.remove();
        reject(new Error('Razorpay checkout could not load.'));
      };
      document.head.appendChild(script);
    }).catch(error => {
      checkoutScript = undefined;
      throw error;
    });
  }
  return checkoutScript;
}

export async function openRazorpayCheckout(payment, token, user) {
  try {
    await loadCheckout();
  } catch (error) {
    return { paid: false, message: error.message };
  }

  return new Promise(resolve => {
    let verifying = false;
    const checkout = new window.Razorpay({
      key: payment.key_id,
      order_id: payment.order_id,
      amount: payment.amount,
      currency: 'INR',
      name: 'Ecommerce Store',
      description: payment.transaction_id,
      prefill: { name: user?.name || '', email: user?.email || '' },
      config: {
        display: {
          blocks: { upi: { name: 'Pay using UPI', instruments: [{ method: 'upi' }] } },
          sequence: ['block.upi'],
          preferences: { show_default_blocks: false },
        },
      },
      handler: async result => {
        verifying = true;
        try {
          const response = await axios.post(`http://localhost:5000/api/orders/${payment.local_order_id}/payment/verify`, result, {
            headers: { Authorization: `Bearer ${token}` },
          });
          resolve({ paid: response.data.payment_status === 'paid', message: 'Payment is awaiting confirmation. Check Order History for updates.' });
        } catch (error) {
          resolve({ paid: false, message: error.response?.data?.msg || 'Payment verification is pending. Check Order History before paying again.' });
        }
      },
      modal: { ondismiss: () => {
        if (!verifying) resolve({ paid: false, message: 'Payment is pending. You can resume it from Order History.' });
      } },
      theme: { color: '#2563eb' },
    });
    try {
      checkout.open();
    } catch {
      resolve({ paid: false, message: 'Unable to open Razorpay. Resume the payment from Order History.' });
    }
  }).catch(() => ({ paid: false, message: 'Unable to open Razorpay. Resume the payment from Order History.' }));
}
