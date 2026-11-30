// Añade a `expect` los matchers de DOM (toBeInTheDocument, toHaveTextContent…)
// y limpia el DOM renderizado entre tests.
import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => {
  cleanup()
})
