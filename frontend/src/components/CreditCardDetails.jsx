import { CreditCard, LockKeyhole } from 'lucide-react';

export const EMPTY_CARD_DETAILS = { cardholder: '', number: '', expiry: '', cvv: '' };
export const DEMO_CARD_NUMBERS = ['4242424242424242', '5555555555554444'];

export default function CreditCardDetails({ details, onChange, disabled }) {
  const change = event => onChange({ ...details, [event.target.name]: event.target.value });

  return (
    <fieldset className="mt-4 rounded-lg border border-gray-200 bg-gray-50 p-4" disabled={disabled}>
      <legend className="flex items-center gap-2 px-1 font-semibold text-gray-900">
        <CreditCard className="h-5 w-5 text-blue-600" /> Credit Card Details
      </legend>
      <div className="space-y-3">
        <div>
          <label htmlFor="cardholder" className="block mb-1 text-sm font-medium">Name on Card</label>
          <input id="cardholder" name="cardholder" value={details.cardholder} onChange={change} required autoComplete="off" placeholder="Demo Customer" className="w-full rounded border bg-white p-2" />
        </div>
        <div>
          <label htmlFor="card-number" className="block mb-1 text-sm font-medium">Card Number</label>
          <input id="card-number" name="number" value={details.number} onChange={change} required inputMode="numeric" autoComplete="off" maxLength={19} placeholder="0000 0000 0000 0000" className="w-full rounded border bg-white p-2" />
        </div>
        <div className="grid grid-cols-2 gap-4">
          <div>
            <label htmlFor="card-expiry" className="block mb-1 text-sm font-medium">Expiry Date</label>
            <input id="card-expiry" name="expiry" value={details.expiry} onChange={change} required autoComplete="off" maxLength={7} placeholder="MM/YY" className="w-full rounded border bg-white p-2" />
          </div>
          <div>
            <label htmlFor="card-cvv" className="block mb-1 text-sm font-medium">CVV</label>
            <input id="card-cvv" name="cvv" type="password" value={details.cvv} onChange={change} required inputMode="numeric" autoComplete="off" maxLength={3} placeholder="123" className="w-full rounded border bg-white p-2" />
          </div>
        </div>
      </div>
      <div className="mt-4 rounded-md border border-blue-100 bg-blue-50 p-3 text-xs text-gray-700">
        <p className="mb-2 flex items-center gap-1.5 font-semibold text-blue-800"><LockKeyhole className="h-3.5 w-3.5" /> Demo cards only</p>
        <p>Use a test card below, any future expiry date and a three-digit CVV. Enter its billing address in the billing and shipping fields and upload matching address proof.</p>
        <dl className="mt-2 space-y-2">
          <div><dt className="font-mono font-semibold">4242 4242 4242 4242</dt><dd>123 Main St, New York, NY</dd></div>
          <div><dt className="font-mono font-semibold">5555 5555 5555 4444</dt><dd>123 Maple Road, Pune, Maharashtra 411001</dd></div>
        </dl>
      </div>
    </fieldset>
  );
}
