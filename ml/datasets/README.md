# Synthetic payment fraud datasets

`payment_transactions.csv` contains 5,500 simulated card, PayPal, UPI and Cash on Delivery transactions. `upi_transactions.csv` contains the PhonePe, Paytm and Google Pay rows from the same dataset.

Each row includes the payment method, six behavioral model features and an `is_fraud` label (`0` for legitimate and `1` for fraudulent). Amounts use the store's simulated dollar amounts. Provider names are illustrative and the records are generated locally. No real payment records or customer details are included.

Generate both CSVs from the project directory with:

```sh
python backend/train_mock_model.py --dataset-only
```

To regenerate the CSVs and retrain the existing XGBoost fraud model:

```sh
python backend/train_mock_model.py
```

Training uses the same six behavior-based features for all providers. `payment_method` is included for dataset analysis, and `upi_transactions.csv` is a filtered subset of the full dataset.
