# Razorpay UPI payments

The existing UPI choices open Razorpay's UPI checkout when a Razorpay merchant account is configured. The project sends amounts in INR paise and verifies the payment on the backend. High-risk and under-review transactions cannot create a Razorpay payment order.

## Merchant account and bank settlement

1. [Create a Razorpay merchant account](https://dashboard.razorpay.com/signup).
2. Complete the merchant's KYC and verify the bank account for settlements in the Razorpay Dashboard. Confirm UPI is available for the account.
3. Generate test API keys first under Account & Settings → API Keys.
4. From `project/backend`, run:

   ```powershell
   python configure_razorpay.py
   ```

   Enter the Key ID and corresponding Key Secret in the terminal. They are verified and saved in the ignored local `.env` file. Restart the backend.
5. Complete a Razorpay test checkout, including payment confirmation and a canceled or retried payment. Use the merchant dashboard to confirm the order and payment records.
6. After KYC activation and UPI availability have been confirmed, enable automatic capture and generate live API keys. Run the configuration script again with those keys. The display distinguishes test mode from live mode. Resolve pending test orders before switching credentials.

The bank account and settlement schedule are maintained in the merchant dashboard. The application does not need the merchant's bank account number or UPI PIN.

## Confirmation and webhooks

The payment callback verifies the signature against the server's stored Razorpay order, then queries the payment API to confirm the exact amount, INR currency, UPI method, and capture status. Customers can resume pending orders or check status from Order History. An order becomes placed only after verified capture.

For a publicly reachable HTTPS deployment, configure the Razorpay webhook endpoint at `/api/orders/razorpay-webhook` for `payment.captured` and `order.paid`, then enter the same webhook secret in the local configuration. Localhost can use the status query and verification callback for testing.

Razorpay setup documentation: https://razorpay.com/docs/payments/set-up
Razorpay integration documentation: https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps
