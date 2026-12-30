// SPDX-License-Identifier: Apache-2.0
export const FORMATS = {
  email: /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/,
  phone: /^\+?[0-9][0-9 .()-]{5,18}[0-9]$/,
  url: /^https?:\/\/\S+$/,
};
