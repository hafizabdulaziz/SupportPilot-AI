import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { createCustomerApi } from './api.ts';
import { CustomerAuthSession } from './session.ts';
import type { CustomerAuthState } from './types.ts';

const CustomerAuthContext = createContext<CustomerAuthSession | null>(null);

export function CustomerAuthProvider({ children }: { children: React.ReactNode }) {
  const session = useMemo(() => new CustomerAuthSession(createCustomerApi()), []);

  useEffect(() => {
    void session.hydrate();
  }, [session]);

  return (
    <CustomerAuthContext.Provider value={session}>
      {children}
    </CustomerAuthContext.Provider>
  );
}

export function useCustomerAuth(): CustomerAuthSession {
  const value = useContext(CustomerAuthContext);
  if (!value) throw new Error('useCustomerAuth must be used inside <CustomerAuthProvider>.');
  return value;
}

export function useCustomerAuthState(): CustomerAuthState {
  const session = useCustomerAuth();
  const [state, setState] = useState<CustomerAuthState>(() => session.getState());

  useEffect(() => {
    setState(session.getState());
    return session.subscribe(() => setState(session.getState()));
  }, [session]);

  return state;
}
