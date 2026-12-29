import React, { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { useNavigate } from 'react-router-dom';
import { ShieldCheck, User, Mail, Lock, ArrowRight, Loader2 } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import toast from 'react-hot-toast';
import axios from 'axios';
import loginBackground from '../assets/login-background.png';

const Login = () => {
  const [isLogin, setIsLogin] = useState(true);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [challenge, setChallenge] = useState(null);
  const [otp, setOtp] = useState('');
  const [resendSeconds, setResendSeconds] = useState(0);
  
  const { login, verifyOtp } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    if (resendSeconds <= 0) return;
    const timer = setTimeout(() => setResendSeconds(previous => previous - 1), 1000);
    return () => clearTimeout(timer);
  }, [resendSeconds]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setIsLoading(true);
    
    try {
      if (challenge) {
        const user = await verifyOtp(challenge, otp);
        toast.success(challenge.purpose === 'signup' ? 'Email verified! Your account is ready.' : `Welcome back, ${user.name}!`);
        navigate(user.role === 'admin' ? '/admin' : '/');
      } else {
        const nextChallenge = isLogin
          ? await login(email, password)
          : (await axios.post('http://localhost:5000/api/auth/signup', { email, password, name })).data;
        setChallenge(nextChallenge);
        setResendSeconds(nextChallenge.resend_after);
        setPassword('');
        setOtp('');
        toast.success('Verification code sent to your email.');
      }
    } catch (err) {
      toast.error(err.response?.data?.msg || 'Authentication failed');
    } finally {
      setIsLoading(false);
    }
  };

  const handleResend = async () => {
    setIsLoading(true);
    try {
      const res = await axios.post('http://localhost:5000/api/auth/resend-otp', {
        email: challenge.email,
        challenge_id: challenge.challenge_id,
      });
      setChallenge(res.data);
      setOtp('');
      setResendSeconds(res.data.resend_after);
      toast.success('A new verification code has been sent.');
    } catch (err) {
      toast.error(err.response?.data?.msg || 'Unable to resend the code.');
    } finally {
      setIsLoading(false);
    }
  };

  const restart = () => {
    setChallenge(null);
    setOtp('');
    setPassword('');
    setResendSeconds(0);
  };

  return (
    <div
      className="min-h-screen flex items-center justify-center bg-orange-100 bg-cover bg-center bg-no-repeat p-4 font-sans relative overflow-hidden"
      style={{ backgroundImage: `url(${loginBackground})` }}
    >
      <div className="absolute inset-0 bg-black/10" aria-hidden="true" />

      <motion.div 
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
        className="w-full max-w-md bg-white/95 backdrop-blur-md rounded-3xl shadow-2xl overflow-hidden border border-white/50 z-10"
      >
        <div className="p-10">
          <div className="flex justify-center mb-8">
            <div className="bg-blue-600 p-3 rounded-2xl shadow-lg shadow-blue-500/30">
              <ShieldCheck className="w-10 h-10 text-white" />
            </div>
          </div>
          
          <h2 className="text-3xl font-extrabold text-center text-gray-900 mb-2">
            {challenge ? 'Verify your email' : isLogin ? 'Welcome Back' : 'Create Account'}
          </h2>
          <p className="text-center text-gray-500 mb-8">
            {challenge ? `Enter the six-digit code sent to ${challenge.email}. It expires in 5 minutes.` : isLogin ? 'Enter your credentials to access your account' : 'Sign up for a secure shopping experience'}
          </p>

          <form onSubmit={handleSubmit} className="space-y-5">
            {challenge ? (
              <div>
                <label htmlFor="otp" className="block text-sm font-semibold text-gray-700 mb-2">Verification code</label>
                <input id="otp" type="text" inputMode="numeric" autoComplete="one-time-code" autoFocus required pattern="[0-9]{6}" maxLength={6} value={otp} onChange={event => setOtp(event.target.value.replace(/[^0-9]/g, '').slice(0, 6))} className="block w-full rounded-xl border border-gray-200 bg-gray-50 px-4 py-3 text-center text-2xl font-semibold tracking-[0.45em] focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="000000" />
              </div>
            ) : (
            <>
            <AnimatePresence mode="popLayout">
              {!isLogin && (
                <motion.div 
                  initial={{ opacity: 0, height: 0, scale: 0.9 }}
                  animate={{ opacity: 1, height: 'auto', scale: 1 }}
                  exit={{ opacity: 0, height: 0, scale: 0.9 }}
                  className="relative"
                >
                  <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                    <User className="h-5 w-5 text-gray-400" />
                  </div>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="block w-full pl-11 pr-4 py-3 bg-gray-50 border border-gray-200 rounded-xl text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition-all"
                    placeholder="Full Name"
                  />
                </motion.div>
              )}
            </AnimatePresence>

            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                <Mail className="h-5 w-5 text-gray-400" />
              </div>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="block w-full pl-11 pr-4 py-3 bg-gray-50 border border-gray-200 rounded-xl text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition-all"
                placeholder="Email address"
              />
            </div>

            <div className="relative">
              <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none">
                <Lock className="h-5 w-5 text-gray-400" />
              </div>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="block w-full pl-11 pr-4 py-3 bg-gray-50 border border-gray-200 rounded-xl text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition-all"
                placeholder="Password (at least 8 characters)"
              />
            </div>
            </>
            )}

            <button
              type="submit"
              disabled={isLoading}
              className="w-full flex justify-center items-center gap-2 py-3 px-4 border border-transparent rounded-xl shadow-md text-sm font-bold text-white bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500 transition-all active:scale-95 disabled:opacity-70 disabled:cursor-not-allowed"
            >
              {isLoading ? (
                <Loader2 className="w-5 h-5 animate-spin" />
              ) : (
                <>
                  {challenge ? 'Verify & Sign In' : isLogin ? 'Send Login Code' : 'Create Account'}
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>
          
          <div className="mt-8 text-center">
            {challenge ? (
              <div className="space-y-3 text-sm">
                <button type="button" disabled={isLoading || resendSeconds > 0} onClick={handleResend} className="font-semibold text-blue-600 hover:underline disabled:text-gray-400 disabled:no-underline">
                  {resendSeconds > 0 ? `Resend code in ${resendSeconds}s` : 'Resend code'}
                </button>
                <div><button type="button" disabled={isLoading} onClick={restart} className="text-gray-600 hover:underline">Use a different email or start again</button></div>
              </div>
            ) : (
            <p className="text-sm text-gray-600">
              {isLogin ? "Don't have an account?" : "Already have an account?"}{' '}
              <button 
                disabled={isLoading}
                onClick={() => { setIsLogin(!isLogin); setEmail(''); setPassword(''); setName(''); }}
                className="font-bold text-blue-600 hover:text-blue-500 hover:underline transition-all"
              >
                {isLogin ? "Sign up" : "Sign in"}
              </button>
            </p>
            )}
          </div>
        </div>
      </motion.div>
    </div>
  );
};

export default Login;
