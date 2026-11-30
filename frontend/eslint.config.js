import globals from 'globals';

export default [{
  files:['src/**/*.js'],
  languageOptions:{globals:globals.browser,ecmaVersion:'latest',sourceType:'module'},
  rules:{'no-undef':'error','no-unreachable':'error'},
}];
