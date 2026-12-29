# Gmail signup and login OTP

Signup sends a six-digit code to the supplied address. The account is created in MongoDB only after verification succeeds. A later login checks the password and sends a fresh code before issuing an access token.

## Connect your Gmail sender

1. Enable Google's [2-Step Verification](https://myaccount.google.com/security) on the Gmail account that will send the codes.
2. Generate an [app password](https://myaccount.google.com/apppasswords) for this project.
3. Open a terminal in the `project/backend` directory and run:

   ```powershell
   python -m pip install -r requirements-auth.txt
   python configure_email.py
   ```

   Enter the sender address and the app password when prompted. The script tests the Gmail SMTP connection and stores the credentials in an ignored `.env` file. Keep this file private.
4. Restart the Flask backend with `python app.py`. Use the frontend's signup form with an email you can access.

The six-digit code expires after five minutes. A code can be used once, with five failed attempts allowed before a new code is necessary. Resend becomes available after 60 seconds.

## Gmail API over HTTPS

Use Gmail API delivery when the network blocks SMTP ports 465 and 587. It uses Google's OAuth authorization and sends messages over HTTPS. Your Google app password is unnecessary for this method.

1. Create a project in [Google Cloud Console](https://console.cloud.google.com/projectcreate).
2. Enable the [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) for that project.
3. Open [Google Auth Platform](https://console.cloud.google.com/auth/overview). Configure the app's branding and external audience, then add your sender Gmail address as a test user.
4. Create an OAuth client with the **Desktop app** application type in [Clients](https://console.cloud.google.com/auth/clients). Download its JSON file. Keep it private.
5. Run the following in `project/backend`:

   ```powershell
   python -m pip install -r requirements-auth.txt
   python configure_gmail_api.py
   ```

   Enter the JSON file path. Sign in to your sender Gmail account in the browser that opens and allow the permission to send mail. You can send a test email to the same account when prompted.
6. Restart the backend and try signup or login. The application stores the OAuth token in an ignored local file and refreshes credentials when needed.

For an external OAuth app left in testing mode, Google may expire its refresh token after seven days. Run the authorization script again if that happens.

## Existing admin account

The seeded admin email `admin@example.com` is a sample address. Run the following once to replace it with an email you own and set a new password while preserving existing orders, products, and other users:

```powershell
python configure_admin.py
```

Sign in with the new admin email and password, then enter the emailed verification code. Existing customers with real email addresses will verify their email on their next login.
