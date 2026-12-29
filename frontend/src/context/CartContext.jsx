import React, { createContext, useState, useContext } from 'react';
import { itemPriceINR } from '../currency';

const CartContext = createContext(null);

export const CartProvider = ({ children }) => {
  const [cart, setCart] = useState([]);

  const addToCart = (product, quantity = 1) => {
    const cartItem = { product_id: product._id, name: product.name, price: product.price, price_inr: itemPriceINR(product), quantity };
    setCart((prev) => {
      const existing = prev.find((item) => item.product_id === product._id);
      if (existing) {
        return prev.map((item) =>
          item.product_id === product._id ? { ...cartItem, quantity: item.quantity + quantity } : item
        );
      }
      return [...prev, cartItem];
    });
  };

  const removeFromCart = (productId) => {
    setCart((prev) => prev.filter(item => item.product_id !== productId));
  };

  const clearCart = () => setCart([]);

  return (
    <CartContext.Provider value={{ cart, addToCart, removeFromCart, clearCart, replaceCart: setCart }}>
      {children}
    </CartContext.Provider>
  );
};

export const useCart = () => useContext(CartContext);
