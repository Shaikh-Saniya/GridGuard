import React, { createContext, useContext, useState, useEffect } from 'react';
import { api } from '../services/apiClient';

const TransformerContext = createContext();

export const TransformerProvider = ({ children }) => {
  const [selectedTransformer, setSelectedTransformer] = useState('TX-101');
  const [transformers, setTransformers] = useState([]);
  const [timeRange, setTimeRange] = useState('7 Days');

  useEffect(() => {
    api.getTransformers()
      .then(txs => {
        const list = Array.isArray(txs) ? txs : (Array.isArray(txs?.value) ? txs.value : []);
        setTransformers(list);
        if (list.length > 0 && selectedTransformer) {
          const exists = list.some(tx => tx.transformer_code === selectedTransformer);
          if (!exists) setSelectedTransformer(list[0].transformer_code);
        } else if (list.length > 0) {
          setSelectedTransformer(list[0].transformer_code);
        }
      })
      .catch(err => console.error('Failed to fetch transformers list:', err));
  }, []);

  return (
    <TransformerContext.Provider value={{
      selectedTransformer,
      setSelectedTransformer,
      transformers,
      timeRange,
      setTimeRange
    }}>
      {children}
    </TransformerContext.Provider>
  );
};

export const useTransformer = () => useContext(TransformerContext);
