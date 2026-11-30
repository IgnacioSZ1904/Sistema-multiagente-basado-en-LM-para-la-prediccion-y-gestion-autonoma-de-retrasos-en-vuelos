import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

/**
 * Une clases condicionales (`clsx`) y resuelve conflictos de Tailwind
 * (`twMerge`): `cn('px-2', 'px-4')` → `'px-4'`. Lo usan los componentes de
 * shadcn/ui para aceptar un `className` que sobrescriba el suyo.
 */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs))
}
