
export default {
  login: {
    kicker: 'Electron microscopy workspace',
    headline: 'Microscopy image analysis platform',
    intro: 'An image analysis platform for electron microscopy, covering the image library, AI detection and segmentation, annotation, model training and statistics.',
    instrument: {
      tem: 'Transmission EM (TEM)',
      sem: 'Scanning EM (SEM)',
      seg: 'Serial-section SEM (SBF-SEM)'
    },
    capability: {
      aiTitle: 'AI analysis',
      aiDesc: 'Detection, segmentation & batch analysis',
      annTitle: 'Annotation',
      annDesc: 'Structure annotation & datasets',
      modelTitle: 'Model training',
      modelDesc: 'Model training & refinement'
    },
    secureAccess: 'Secure Access',
    title: 'Sign in',
    username: 'Username',
    password: 'Password',
    usernamePlaceholder: 'Enter username',
    passwordPlaceholder: 'Enter password',
    submit: 'Enter platform',
    noAccount: 'No account?',
    registerLink: 'Self-register (approval required)',
    success: 'Signed in successfully'
  },
  register: {
    title: 'Create account',
    subtitle: 'Your request will be reviewed by an administrator before login is enabled.',
    username: 'Username',
    usernamePlaceholder: 'Login name',
    password: 'Password',
    passwordPlaceholder: 'At least 6 characters',
    confirmPassword: 'Confirm password',
    fullName: 'Full name',
    fullNamePlaceholder: 'Your legal name',
    email: 'Email',
    institution: 'Institution',
    researchGroup: 'Research group',
    researchGroupPlaceholder: 'Enter your research group name',
    groupLeader: 'Group leader (PI)',
    groupLeaderPlaceholder: 'Enter the group leader’s name',
    project: 'Project',
    projectPlaceholder: 'Enter your project name',
    groupProjectHint: 'An administrator reviews your request and assigns the group/project; you cannot sign in until approved.',
    submit: 'Submit registration',
    hasAccount: 'Already have an account?',
    backLogin: 'Back to sign in',
    success: 'Registration submitted. Please wait for administrator approval.'
  },
  validation: {
    usernameRequired: 'Please enter username',
    passwordRequired: 'Please enter password',
    registerUsernameRequired: 'Please enter username',
    passwordMin: 'Password must be at least 6 characters',
    confirmPasswordRequired: 'Please confirm password',
    passwordMismatch: 'Passwords do not match',
    researchGroupRequired: 'Please enter research group name',
    groupLeaderRequired: 'Please enter group leader name',
    projectRequired: 'Please enter project name',
    fullNameRequired: 'Please enter your full name'
  }
}
