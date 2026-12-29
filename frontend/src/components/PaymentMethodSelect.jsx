import { useRef, useState } from 'react';
import { Banknote, Check, ChevronDown, CreditCard } from 'lucide-react';

const paymentOptions = [
  { value: 'credit_card', label: 'Credit Card' },
  { value: 'paypal', label: 'PayPal', logo: 'paypal.svg' },
  { value: 'upi_phonepe', label: 'PhonePe', logo: 'phonepe.svg' },
  { value: 'upi_paytm', label: 'Paytm', logo: 'paytm.svg' },
  { value: 'upi_googlepay', label: 'Google Pay', logo: 'googlepay.svg' },
  { value: 'cash_on_delivery', label: 'Cash on Delivery', Icon: Banknote },
];

const PaymentLabel = ({ option }) => {
  const Icon = option.Icon || CreditCard;
  return (
    <>
      <span className="flex h-7 w-16 shrink-0 items-center justify-center">
        {option.logo ? (
          <img src={`/payment-logos/${option.logo}`} alt="" className="max-h-6 max-w-full object-contain" />
        ) : (
          <Icon className="h-6 w-6 text-gray-600" aria-hidden="true" />
        )}
      </span>
      <span>{option.label}</span>
    </>
  );
};

export default function PaymentMethodSelect({ value, onChange, cashOnDeliveryAvailable = true }) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef(null);
  const selected = paymentOptions.find(option => option.value === value);
  const availableOptions = paymentOptions.filter(option => cashOnDeliveryAvailable || option.value !== 'cash_on_delivery');

  const close = () => {
    setOpen(false);
    triggerRef.current?.focus();
  };

  return (
    <div
      className="relative"
      onBlur={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={event => {
        if (event.key === 'Escape' && open) {
          event.preventDefault();
          close();
        }
      }}
    >
      <button
        ref={triggerRef}
        type="button"
        id="payment-method"
        aria-labelledby="payment-method-label payment-method"
        aria-expanded={open}
        aria-controls="payment-method-options"
        onClick={() => setOpen(previous => !previous)}
        className="flex w-full items-center gap-3 rounded border bg-white px-3 py-2 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600"
      >
        <PaymentLabel option={selected} />
        <ChevronDown className={`ml-auto h-4 w-4 text-gray-500 ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </button>
      {open && (
        <div id="payment-method-options" className="absolute z-20 mt-1 w-full overflow-hidden rounded-md border bg-white py-1 shadow-lg">
          {availableOptions.map(option => (
            <button
              key={option.value}
              type="button"
              aria-pressed={option.value === value}
              onClick={() => {
                onChange(option.value);
                close();
              }}
              className={`flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-blue-50 focus-visible:bg-blue-50 focus-visible:outline-none ${option.value === value ? 'bg-blue-50 text-blue-700' : 'text-gray-700'}`}
            >
              <PaymentLabel option={option} />
              {option.value === value && <Check className="ml-auto h-4 w-4" aria-hidden="true" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
