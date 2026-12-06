import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { messages } from "./messages";

export type Language = "en" | "ka";
export type MessageKey = keyof typeof messages;
type MessageValues = Record<string, string | number>;
type Translate = (key: MessageKey, values?: MessageValues) => string;

const storageKey = "gaia-wallet-language";
const LanguageContext = createContext<{
  language: Language;
  setLanguage: (language: Language) => void;
  t: Translate;
} | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(() => {
    try {
      return localStorage.getItem(storageKey) === "ka" ? "ka" : "en";
    } catch {
      return "en";
    }
  });

  useEffect(() => {
    document.documentElement.lang = language;
    document.title = messages.walletName[language === "ka" ? 1 : 0];
    try {
      localStorage.setItem(storageKey, language);
    } catch {
      // The language can still be changed when storage is unavailable.
    }
  }, [language]);

  const t: Translate = (key, values) => {
    const message = messages[key][language === "ka" ? 1 : 0];
    return values
      ? message.replace(/\{(\w+)\}/g, (placeholder, name) =>
          Object.hasOwn(values, name) ? String(values[name]) : placeholder
        )
      : message;
  };

  return (
    <LanguageContext.Provider value={{ language, setLanguage, t }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  const context = useContext(LanguageContext);
  if (!context) throw new Error("LanguageProvider is missing");
  return context;
}
