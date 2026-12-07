import React, { useState } from 'react';
import { useLocation } from 'react-router-dom';
import Sidebar from './Sidebar';

export default function Layout({ children }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const { pathname } = useLocation();
  const isMotor = pathname.startsWith('/motor') || pathname.startsWith('/monitor');

  return (
    <div
      data-theme={isMotor ? 'motor' : 'transformer'}
      className={`app-shell min-h-screen text-[#F3F0F7] flex ${isMotor ? 'theme-motor' : 'theme-transformer'}`}
    >
      {/* Persistent Left Sidebar */}
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      {/* Mobile Backdrop */}
      {sidebarOpen && (
        <div
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-black/70 backdrop-blur-sm md:hidden"
        />
      )}

      {/* Main Content Viewport */}
      <main className="flex-1 md:ml-60 px-5 sm:px-8 lg:px-10 py-6 sm:py-7 min-w-0 max-w-[1440px]">
        {React.Children.map(children, (child) =>
          React.isValidElement(child)
            ? React.cloneElement(child, { onMenuClick: () => setSidebarOpen(true) })
            : child
        )}
      </main>
    </div>
  );
}
