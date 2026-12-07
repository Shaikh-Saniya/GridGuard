import React from 'react';
import { AuthProvider } from '../contexts/AuthContext';
import { TransformerProvider } from '../contexts/TransformerContext';
import { SampleDataProvider } from '../contexts/SampleDataContext';

export default function Providers({ children }) {
  return (
    <AuthProvider>
      <TransformerProvider>
        <SampleDataProvider>{children}</SampleDataProvider>
      </TransformerProvider>
    </AuthProvider>
  );
}
