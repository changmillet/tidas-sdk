/**
 * Core module exports
 * Provides unified access to all Tidas SDK functionality
 */

// Object-oriented entities and factories (NEW)
export * from './factories';

// Validation configuration system
export * from './config/ValidationConfig';
export * from './config/GlobalConfig';
export * from './validation/cas-number';
export * from './validation/tidas-languages';

// Utility functions
export { deepClone, merge, get, set, updatePath } from '../utils/object-utils';

export * from './validation/process-semantics';
export * from './validation/process-exchange-amount';

export * from './validation/process-flow-reference-name';
