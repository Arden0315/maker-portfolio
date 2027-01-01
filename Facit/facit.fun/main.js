let questions = [];
let currentQuestionIndex = 0;
let correctAnswers = 0;
let numQuestions = 10; 
let gameMode = 'latin-to-english'; // Default game mode
let lexicon;
let incorrectQuestions = [];
let incorrectSound = new Audio('minime.mp3');
let resultSound = new Audio('eheu.mp3');
let scoreSubmitted = false; 
let quizEnded = false; 
let bgmEnabled = false; // Default BGM to off
let soundEffectsEnabled = true; 
let bgmContext;
let bgmSource;
let bgmBuffer;

window.addEventListener('load', () => {
  fetchSplash();
  fetchLexicon();
  showStartScreen();
  document.getElementById('leaderboard-button').onclick = showLeaderboardScreen; // Add leaderboard button event
  document.getElementById('lexicon-button').onclick = showLexiconScreen; 
  document.getElementById('end-quiz-button').onclick = endQuizEarly; 
  applyBackgroundColor(); 
  loadSettings(); 
  loadBGM(); // Load BGM when the window loads
});

// New function to end the quiz early
function endQuizEarly() {
  stopBGM();
  showResults();
}

// New function to display the leaderboard screen
function showLeaderboardScreen() {
  hideAllScreens();
  fetch('record.php') // Fetch records via PHP script
    .then(response => response.json())
    .then(data => {
      const leaderboardContent = document.getElementById('leaderboard-content');
      leaderboardContent.innerHTML = ''; // Clear previous content

      const sortedScores = Object.entries(data).sort((a, b) => b[1] - a[1]);
      sortedScores.forEach(([name, score], index) => {
        const scoreElement = document.createElement('div');
        scoreElement.classList.add('leaderboard-entry');
        scoreElement.innerHTML = `<p>${index + 1}. ${name}: ${score}</p>`;
        leaderboardContent.appendChild(scoreElement);
      });

      document.getElementById('leaderboard-screen-container').style.display = 'flex';
    });

  document.getElementById('back-from-leaderboard-button').onclick = showStartScreen;
}

// New function to display the lexicon screen
function showLexiconScreen() {
  hideAllScreens();
  const lexiconContent = document.getElementById('lexicon-content');
  lexiconContent.innerHTML = ''; // Clear previous content

  const categories = ['noun', 'verb', 'adjective', 'preposition', 'conjunction', 'adverb'];
  categories.forEach(category => {
    const categoryData = lexicon.filter(item => item.partOfSpeech === category);
    if (categoryData.length > 0) {
      const categoryElement = document.createElement('div');
      categoryElement.innerHTML = `<h3>${capitalizeFirstLetter(category)}s</h3>`;
      categoryData.forEach(item => {
        const itemElement = document.createElement('p');
        itemElement.innerHTML = `<strong>${item.forms.join(', ')}</strong>: ${item.definition.join(', ')}`;
        if (category === 'noun') {
          itemElement.innerHTML += ` <em>(${item.gender}.)</em>`;
        } else if (category === 'preposition') {
          itemElement.innerHTML += ` <em>(${item.case}.)</em>`;
        }
        categoryElement.appendChild(itemElement);
      });
      lexiconContent.appendChild(categoryElement);
    }
  });

  document.getElementById('lexicon-screen-container').style.display = 'flex';
  document.getElementById('back-from-lexicon-button').onclick = showStartScreen;
}

function conjugateVerb(principalParts, conjugation, person, number, tense, voice, mood) {
}

function shuffleArray(array) {
  for (let i = array.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [array[i], array[j]] = [array[j], array[i]];
  }
  return array;
}

// Fetch splash text and display it on the start screen
function fetchSplash() {
  fetch('splash.json')
    .then(response => response.json())
    .then(data => {
      const splashTextElement = document.getElementById('splash-text');
      splashTextElement.textContent = data[Math.floor(Math.random() * data.length)];
    });
}

// Modify lexicon loading to include partOfSpeech
function fetchLexicon() {
  fetch('lexicon.json')
    .then(response => response.json())
    .then(data => {
      lexicon = [
        ...data.noun.map(word => ({ ...word, partOfSpeech: 'noun' })),
        ...data.verb.map(word => ({ ...word, partOfSpeech: 'verb' })),
        ...data.adjective.map(word => ({ ...word, partOfSpeech: 'adjective' })),
        ...data.preposition.map(word => ({ ...word, partOfSpeech: 'preposition' })),
        ...data.conjunction.map(word => ({ ...word, partOfSpeech: 'conjunction' })),
        ...data.adverb.map(word => ({ ...word, partOfSpeech: 'adverb' }))
      ];
      questions = shuffleArray(lexicon).slice(0, numQuestions);
    });
}

// Display the start screen
function showStartScreen() {
  hideAllScreens();
  document.getElementById('start-screen-container').style.display = 'flex';
  document.getElementById('start-button').onclick = startGame;
  document.getElementById('settings-button').onclick = showSettingsScreen;
  document.getElementById('about-button').onclick = showAboutScreen;
}

// Display the settings screen
function showSettingsScreen() {
  hideAllScreens();
  document.getElementById('settings-screen-container').style.display = 'flex';
  document.getElementById('save-settings').onclick = saveSettings;
  document.getElementById('back-button').onclick = showStartScreen;
}

// Display the about screen
function showAboutScreen() {
  hideAllScreens();
  document.getElementById('about-screen-container').style.display = 'flex';
  document.getElementById('back-from-about-button').onclick = showStartScreen;
}

// Save settings and return to the start screen
function saveSettings() {
  numQuestions = parseInt(document.getElementById('num-questions').value);
  gameMode = document.querySelector('input[name="game-mode"]:checked').value;
  const backgroundColor = document.getElementById('background-color').value;
  localStorage.setItem('backgroundColor', backgroundColor); // Save the background color
  applyBackgroundColor(); // Apply the background color
  bgmEnabled = document.getElementById('bgm-toggle').checked;
  soundEffectsEnabled = document.getElementById('sound-effects-toggle').checked;
  localStorage.setItem('bgmEnabled', bgmEnabled);
  localStorage.setItem('soundEffectsEnabled', soundEffectsEnabled);
  showStartScreen();
}

// New function to apply the background color
function applyBackgroundColor() {
  const savedColor = localStorage.getItem('backgroundColor') || '#121212';
  document.body.style.backgroundColor = savedColor;
  document.getElementById('background-color').value = savedColor;
}

// New function to load settings from localStorage
function loadSettings() {
  bgmEnabled = JSON.parse(localStorage.getItem('bgmEnabled')) ?? false; // Default BGM to off
  soundEffectsEnabled = JSON.parse(localStorage.getItem('soundEffectsEnabled')) ?? true;
  document.getElementById('bgm-toggle').checked = bgmEnabled;
  document.getElementById('sound-effects-toggle').checked = soundEffectsEnabled;
}

// Start the game
function startGame() {
  resetGame();
  if (bgmEnabled) {
    playBGM();
  }
  showQuestion();
}

// Update showQuestion to use partOfSpeech instead of forms.length
function showQuestion() {
  hideAllScreens();
  if (currentQuestionIndex >= questions.length) {
    showResults();
    return;
  }

  const question = questions[currentQuestionIndex];
  let contextHTML = '';
  if (question.context && gameMode === 'latin-to-english') {
    contextHTML = `<div class="context">Context: ${question.context}</div>`;
  }

  document.getElementById('question-number').textContent = `Question ${currentQuestionIndex + 1} of ${questions.length}`; 

  if (gameMode === 'latin-to-english') {
    document.getElementById('question').innerHTML = `<strong>${question.forms[0]}</strong>${contextHTML}`;
    document.getElementById('part-of-speech').style.display = 'block';
    document.querySelectorAll('input[name="part-of-speech"]').forEach(input => input.checked = false);
    document.getElementById('noun-inputs').style.display = 'none';
    document.getElementById('verb-inputs').style.display = 'none';
    document.getElementById('adjective-inputs').style.display = 'none';
    document.getElementById('preposition-inputs').style.display = 'none';
    document.getElementById('conjunction-inputs').style.display = 'none';
    document.getElementById('adverb-inputs').style.display = 'none';
    document.getElementById('english-to-latin-noun-inputs').style.display = 'none';
    document.getElementById('english-to-latin-verb-inputs').style.display = 'none';
    document.getElementById('english-to-latin-adjective-inputs').style.display = 'none';
    document.getElementById('english-to-latin-preposition-inputs').style.display = 'none';
    document.getElementById('english-to-latin-conjunction-inputs').style.display = 'none';
    document.getElementById('english-to-latin-adverb-inputs').style.display = 'none';
    document.getElementById('submit-answer').style.display = 'none'; // Hide submit button initially
    document.getElementById('quiz-screen-container').style.display = 'flex';

    document.querySelectorAll('input[name="part-of-speech"]').forEach(input => {
      input.onchange = () => {
        const partOfSpeech = input.value;
        document.getElementById('submit-answer').style.display = 'block'; // Show submit button when a part of speech is selected
        if (partOfSpeech === 'noun') {
          document.getElementById('noun-inputs').style.display = 'block';
          document.getElementById('verb-inputs').style.display = 'none';
          document.getElementById('adjective-inputs').style.display = 'none';
          document.getElementById('preposition-inputs').style.display = 'none';
          document.getElementById('conjunction-inputs').style.display = 'none';
          document.getElementById('adverb-inputs').style.display = 'none';
        } else if (partOfSpeech === 'verb') {
          document.getElementById('noun-inputs').style.display = 'none';
          document.getElementById('verb-inputs').style.display = 'block';
          document.getElementById('adjective-inputs').style.display = 'none';
          document.getElementById('preposition-inputs').style.display = 'none';
          document.getElementById('conjunction-inputs').style.display = 'none';
          document.getElementById('adverb-inputs').style.display = 'none';
        } else if (partOfSpeech === 'adjective') {
          document.getElementById('noun-inputs').style.display = 'none';
          document.getElementById('verb-inputs').style.display = 'none';
          document.getElementById('adjective-inputs').style.display = 'block';
          document.getElementById('preposition-inputs').style.display = 'none';
          document.getElementById('conjunction-inputs').style.display = 'none';
          document.getElementById('adverb-inputs').style.display = 'none';
        } else if (partOfSpeech === 'preposition') {
          document.getElementById('noun-inputs').style.display = 'none';
          document.getElementById('verb-inputs').style.display = 'none';
          document.getElementById('adjective-inputs').style.display = 'none';
          document.getElementById('preposition-inputs').style.display = 'block';
          document.getElementById('conjunction-inputs').style.display = 'none';
          document.getElementById('adverb-inputs').style.display = 'none';
        } else if (partOfSpeech === 'conjunction') {
          document.getElementById('noun-inputs').style.display = 'none';
          document.getElementById('verb-inputs').style.display = 'none';
          document.getElementById('adjective-inputs').style.display = 'none';
          document.getElementById('preposition-inputs').style.display = 'none';
          document.getElementById('conjunction-inputs').style.display = 'block';
          document.getElementById('adverb-inputs').style.display = 'none';
        } else if (partOfSpeech === 'adverb') {
          document.getElementById('noun-inputs').style.display = 'none';
          document.getElementById('verb-inputs').style.display = 'none';
          document.getElementById('adjective-inputs').style.display = 'none';
          document.getElementById('preposition-inputs').style.display = 'none';
          document.getElementById('conjunction-inputs').style.display = 'none';
          document.getElementById('adverb-inputs').style.display = 'block';
        } else {
          document.getElementById('noun-inputs').style.display = 'none';
          document.getElementById('verb-inputs').style.display = 'none';
          document.getElementById('adjective-inputs').style.display = 'none';
          document.getElementById('preposition-inputs').style.display = 'none';
          document.getElementById('conjunction-inputs').style.display = 'none';
          document.getElementById('adverb-inputs').style.display = 'none';
        }
      };
    });
  } else if (gameMode === 'english-to-latin') {
    document.getElementById('question').innerHTML = `<strong>${question.definition.join(', ')}</strong>`;
    document.getElementById('part-of-speech').style.display = 'none';
    document.getElementById('noun-inputs').style.display = 'none';
    document.getElementById('verb-inputs').style.display = 'none';
    document.getElementById('adjective-inputs').style.display = 'none';
    document.getElementById('preposition-inputs').style.display = 'none';
    document.getElementById('conjunction-inputs').style.display = 'none';
    document.getElementById('adverb-inputs').style.display = 'none';
    document.getElementById('english-to-latin-noun-inputs').style.display = 'none';
    document.getElementById('english-to-latin-verb-inputs').style.display = 'none';
    document.getElementById('english-to-latin-adjective-inputs').style.display = 'none';
    document.getElementById('english-to-latin-preposition-inputs').style.display = 'none';
    document.getElementById('english-to-latin-conjunction-inputs').style.display = 'none';
    document.getElementById('english-to-latin-adverb-inputs').style.display = 'none';
    document.getElementById('submit-answer').style.display = 'block'; // Show submit button for english-to-latin mode
    document.getElementById('quiz-screen-container').style.display = 'flex';

    // Use partOfSpeech to determine which input fields to display
    if (question.partOfSpeech === 'noun') {
      document.getElementById('english-to-latin-noun-inputs').style.display = 'block';
    } else if (question.partOfSpeech === 'verb') {
      document.getElementById('english-to-latin-verb-inputs').style.display = 'block';
    } else if (question.partOfSpeech === 'adjective') {
      document.getElementById('english-to-latin-adjective-inputs').style.display = 'block';
    } else if (question.partOfSpeech === 'preposition') {
      document.getElementById('english-to-latin-preposition-inputs').style.display = 'block';
    } else if (question.partOfSpeech === 'conjunction') {
      document.getElementById('english-to-latin-conjunction-inputs').style.display = 'block';
    } else if (question.partOfSpeech === 'adverb') {
      document.getElementById('english-to-latin-adverb-inputs').style.display = 'block';
    }
  }

  document.getElementById('submit-answer').onclick = checkAnswer;
}

function playAudio(audio) {
  if (soundEffectsEnabled) {
    if (!audio.paused) {
      audio.pause();
      audio.currentTime = 0;
    }
    audio.play();
  }
}

// Modify incorrectQuestions to store detailed mistake information
function checkAnswer() {
  const question = questions[currentQuestionIndex];
  let isCorrect = true;
  let userAnswers = {};

  if (gameMode === 'latin-to-english') {
    const partOfSpeech = document.querySelector('input[name="part-of-speech"]:checked').value;

    // Validate part of speech
    if (partOfSpeech !== question.partOfSpeech) {
      isCorrect = false;
      userAnswers.partOfSpeech = {
        user: partOfSpeech,
        correct: question.partOfSpeech
      };
    }

    if (isCorrect) {
      if (partOfSpeech === 'noun') {
        const userGenitive = document.getElementById('genitive').value.trim();
        const userGender = document.querySelector('input[name="gender"]:checked').value; // Update to use radio button
        const userDefinition = document.getElementById('noun-definition').value.trim().toLowerCase();
  
        isCorrect = userGenitive === question.forms[1] && userGender === question.gender && question.definition.includes(userDefinition);
        
        if (!isCorrect) {
          userAnswers = {
            partOfSpeech: {
              user: partOfSpeech,
              correct: question.partOfSpeech
            },
            genitive: {
              user: userGenitive,
              correct: question.forms[1]
            },
            gender: {
              user: userGender,
              correct: question.gender
            },
            definition: {
              user: userDefinition,
              correct: question.definition.join(', ')
            }
          };
        }
      } else if (partOfSpeech === 'verb') {
        const userPrincipalParts = [
          document.getElementById('principal-part-2').value.trim(),
          document.getElementById('principal-part-3').value.trim(),
          document.getElementById('principal-part-4').value.trim()
        ];
        const userDefinition = document.getElementById('verb-definition').value.trim().toLowerCase();
  
        // Check if the fourth principal part ends with 'um' or 'us'
        const correctFourthPart = question.forms[3].replace(/um$/, 'us');
        isCorrect = userPrincipalParts.every((part, index) => part === question.forms[index + 1] || (index === 2 && part === correctFourthPart)) && question.definition.includes(userDefinition);
        
        if (!isCorrect) {
          userAnswers = {
            partOfSpeech: {
              user: partOfSpeech,
              correct: question.partOfSpeech
            },
            principalParts: {
              user: userPrincipalParts.join(', '),
              correct: question.forms.slice(1).join(', ')
            },
            definition: {
              user: userDefinition,
              correct: question.definition.join(', ')
            }
          };
        }
      } else if (partOfSpeech === 'adjective') {
        const userFeminine = document.getElementById('feminine').value.trim();
        const userNeuter = document.getElementById('neuter').value.trim();
        const userDefinition = document.getElementById('adjective-definition').value.trim().toLowerCase();
  
        isCorrect = userFeminine === question.forms[1] && userNeuter === question.forms[2] && question.definition.includes(userDefinition);
        
        if (!isCorrect) {
          userAnswers = {
            partOfSpeech: {
              user: partOfSpeech,
              correct: question.partOfSpeech
            },
            feminine: {
              user: userFeminine,
              correct: question.forms[1]
            },
            neuter: {
              user: userNeuter,
              correct: question.forms[2]
            },
            definition: {
              user: userDefinition,
              correct: question.definition.join(', ')
            }
          };
        }
      } else if (partOfSpeech === 'preposition') {
        const userCase = document.querySelector('input[name="case"]:checked').value; // Update to use radio button
        const userDefinition = document.getElementById('preposition-definition').value.trim().toLowerCase();
  
        isCorrect = userCase === question.case && question.definition.includes(userDefinition);
        
        if (!isCorrect) {
          userAnswers = {
            partOfSpeech: {
              user: partOfSpeech,
              correct: question.partOfSpeech
            },
            case: {
              user: userCase,
              correct: question.case
            },
            definition: {
              user: userDefinition,
              correct: question.definition.join(', ')
            }
          };
        }
      } else if (partOfSpeech === 'conjunction') {
        const userDefinition = document.getElementById('conjunction-definition').value.trim().toLowerCase();
  
        isCorrect = question.definition.includes(userDefinition);
        
        if (!isCorrect) {
          userAnswers = {
            partOfSpeech: {
              user: partOfSpeech,
              correct: question.partOfSpeech
            },
            definition: {
              user: userDefinition,
              correct: question.definition.join(', ')
            }
          };
        }
      } else if (partOfSpeech === 'adverb') {
        const userDefinition = document.getElementById('adverb-definition').value.trim().toLowerCase();
  
        isCorrect = question.definition.includes(userDefinition);
        
        if (!isCorrect) {
          userAnswers = {
            partOfSpeech: {
              user: partOfSpeech,
              correct: question.partOfSpeech
            },
            definition: {
              user: userDefinition,
              correct: question.definition.join(', ')
            }
          };
        }
      }
    }
  } else if (gameMode === 'english-to-latin') {
    if (question.partOfSpeech === 'noun') {
      const userNominative = document.getElementById('nominative').value.trim();
      const userGenitive = document.getElementById('genitive-etl').value.trim();
      const userGender = document.querySelector('input[name="gender-etl"]:checked').value; // Update to use radio button

      isCorrect = userNominative === question.forms[0] && userGenitive === question.forms[1] && userGender === question.gender;
      
      if (!isCorrect) {
        userAnswers = {
          nominative: {
            user: userNominative,
            correct: question.forms[0]
          },
          genitive: {
            user: userGenitive,
            correct: question.forms[1]
          },
          gender: {
            user: userGender,
            correct: question.gender
          }
        };
      }
    } else if (question.partOfSpeech === 'verb') {
      const userPrincipalParts = [
        document.getElementById('principal-part-1-etl').value.trim(),
        document.getElementById('principal-part-2-etl').value.trim(),
        document.getElementById('principal-part-3-etl').value.trim(),
        document.getElementById('principal-part-4-etl').value.trim()
      ];

      // Check if the fourth principal part ends with 'um' or 'us'
      const correctFourthPart = question.forms[3].replace(/um$/, 'us');
      isCorrect = userPrincipalParts.every((part, index) => part === question.forms[index] || (index === 3 && part === correctFourthPart));
      
      if (!isCorrect) {
        userAnswers = {
          principalParts: {
            user: userPrincipalParts.join(', '),
            correct: question.forms.join(', ')
          }
        };
      }
    } else if (question.partOfSpeech === 'adjective') {
      const userMasculine = document.getElementById('masculine-etl').value.trim();
      const userFeminine = document.getElementById('feminine-etl').value.trim();
      const userNeuter = document.getElementById('neuter-etl').value.trim();

      isCorrect = userMasculine === question.forms[0] && userFeminine === question.forms[1] && userNeuter === question.forms[2];
      
      if (!isCorrect) {
        userAnswers = {
          masculine: {
            user: userMasculine,
            correct: question.forms[0]
          },
          feminine: {
            user: userFeminine,
            correct: question.forms[1]
          },
          neuter: {
            user: userNeuter,
            correct: question.forms[2]
          }
        };
      }
    } else if (question.partOfSpeech === 'preposition') {
      const userCase = document.querySelector('input[name="case-etl"]:checked').value; // Update to use radio button
      const userPreposition = document.getElementById('preposition-etl').value.trim().toLowerCase();

      isCorrect = userCase === question.case && question.forms.includes(userPreposition);
      
      if (!isCorrect) {
        userAnswers = {
          case: {
            user: userCase,
            correct: question.case
          },
          preposition: {
            user: userPreposition,
            correct: question.forms.join(', ')
          }
        };
      }
    } else if (question.partOfSpeech === 'conjunction') {
      const userConjunction = document.getElementById('conjunction-etl').value.trim().toLowerCase();

      isCorrect = question.forms.includes(userConjunction);
      
      if (!isCorrect) {
        userAnswers = {
          conjunction: {
            user: userConjunction,
            correct: question.forms.join(', ')
          }
        };
      }
    } else if (question.partOfSpeech === 'adverb') {
      const userAdverb = document.getElementById('adverb-etl').value.trim().toLowerCase();

      isCorrect = question.forms.includes(userAdverb);
      
      if (!isCorrect) {
        userAnswers = {
          adverb: {
            user: userAdverb,
            correct: question.forms.join(', ')
          }
        };
      }
    }
  }

  if (isCorrect) {
    correctAnswers++;
  } else {
    incorrectQuestions.push({
      question: question,
      userAnswers: userAnswers,
      questionIndex: currentQuestionIndex 
    });
    // Play 'minime.mp3' when the answer is incorrect
    playAudio(incorrectSound);
  }

  // Clear input fields
  document.getElementById('genitive').value = '';
  document.querySelectorAll('input[name="gender"]').forEach(input => input.checked = false); // Clear radio button selection
  document.getElementById('noun-definition').value = '';
  document.getElementById('principal-part-2').value = '';
  document.getElementById('principal-part-3').value = '';
  document.getElementById('principal-part-4').value = '';
  document.getElementById('verb-definition').value = '';
  document.getElementById('feminine').value = '';
  document.getElementById('neuter').value = '';
  document.getElementById('adjective-definition').value = '';
  document.querySelectorAll('input[name="case"]').forEach(input => input.checked = false); // Clear radio button selection
  document.getElementById('preposition-definition').value = '';
  document.getElementById('conjunction-definition').value = '';
  document.getElementById('adverb-definition').value = '';
  document.getElementById('nominative').value = '';
  document.getElementById('genitive-etl').value = '';
  document.querySelectorAll('input[name="gender-etl"]').forEach(input => input.checked = false); // Clear radio button selection
  document.getElementById('principal-part-1-etl').value = '';
  document.getElementById('principal-part-2-etl').value = '';
  document.getElementById('principal-part-3-etl').value = '';
  document.getElementById('principal-part-4-etl').value = '';
  document.getElementById('masculine-etl').value = '';
  document.getElementById('feminine-etl').value = '';
  document.getElementById('neuter-etl').value = '';
  document.querySelectorAll('input[name="case-etl"]').forEach(input => input.checked = false); // Clear radio button selection
  document.getElementById('preposition-etl').value = '';
  document.getElementById('conjunction-etl').value = '';
  document.getElementById('adverb-etl').value = '';

  currentQuestionIndex++;
  showQuestion();
}

// Display the results screen
function showResults() {
  hideAllScreens();
  stopBGM();
  document.querySelector('.results').innerHTML = `You answered ${correctAnswers} out of ${questions.length} questions correctly.`;
  document.getElementById('results-screen-container').style.display = 'flex';

  document.getElementById('home-button').onclick = showStartScreen;
  document.getElementById('restart-game').onclick = restartGame;
  
  // Add onclick for the new review button
  document.getElementById('review-button').onclick = showReviewScreen;

  // Play 'eheu.mp3' when displaying results if correct answer rate is below 60% and quiz just ended
  if (!quizEnded && correctAnswers / questions.length < 0.6) {
    playAudio(resultSound);
  }

  quizEnded = true; // Set the flag to true after showing results

  // Add onclick for the new submit score button
  document.getElementById('submit-score-button').onclick = showScoreSubmissionScreen;
}

// New function to display the review screen
function showReviewScreen() {
  hideAllScreens(); // Ensure all other screens are hidden
  const reviewContent = document.getElementById('review-content');
  reviewContent.innerHTML = ''; // Clear previous content

  if (incorrectQuestions.length === 0) {
    reviewContent.innerHTML = '<p>No incorrect answers to review. Great job!</p>';
  } else {
    incorrectQuestions.forEach((item, index) => {
      const { question, userAnswers, questionIndex } = item; // Add questionIndex
      const questionElement = document.createElement('div');
      questionElement.classList.add('review-question');
      questionElement.innerHTML = `
        <p><strong>Question ${questionIndex + 1}:</strong> ${gameMode === 'latin-to-english' ? question.forms[0] : question.definition.join(', ')}</p>
        ${formatUserMistakes(userAnswers)}
      `;
      reviewContent.appendChild(questionElement);
    });
  }

  document.getElementById('review-screen-container').style.display = 'flex';
  
  document.getElementById('back-from-review-button').onclick = showResults; // Ensure showResults hides the review screen
}

// New function to display the score submission screen
function showScoreSubmissionScreen() {
  hideAllScreens();
  document.getElementById('score-submission-screen').style.display = 'flex';
  document.getElementById('submit-score').onclick = submitScore;
  document.getElementById('cancel-submit-score').onclick = showResults;
}

// Function to submit the score
function submitScore() {
  if (scoreSubmitted) {
    alert('Score has already been submitted.');
    return;
  }

  const playerName = document.getElementById('player-name').value.trim();
  if (playerName === '') {
    alert('Please enter your name.');
    return;
  }

  // Send the score to 'record.php' using fetch
  fetch('record.php', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      name: playerName,
      score: correctAnswers,
      numQuestions: questions.length // Include the number of questions
    })
  })
  .then(response => response.json())
  .then(data => {
    alert('Score submitted successfully.');
    scoreSubmitted = true; // Set the flag to true after successful submission
    showResults();
  })
  .catch(error => {
    console.error('Error submitting score:', error);
    alert('Failed to submit score.');
    showResults();
  });
}

// Helper function to format user mistakes
function formatUserMistakes(userAnswers) {
  let html = '<div class="mistakes">';
  for (const [key, value] of Object.entries(userAnswers)) {
    if (value.user !== value.correct) {
      html += `<p><strong>${capitalizeFirstLetter(key)}:</strong> Your answer: ${value.user} | Correct answer: ${value.correct}</p>`;
    }
  }
  html += '</div>';
  return html;
}

// Helper function to capitalize first letter
function capitalizeFirstLetter(string) {
  return string.charAt(0).toUpperCase() + string.slice(1);
}

// Restart the game
function restartGame() {
  resetGame();
  if (bgmEnabled) {
    playBGM(); // Ensure BGM plays when restarting the game
  }
  showQuestion();
}

// Reset the game state
function resetGame() {
  currentQuestionIndex = 0;
  correctAnswers = 0;
  incorrectQuestions = [];
  scoreSubmitted = false; // Reset the flag when the game is reset
  quizEnded = false; // Reset the flag when the game is reset
  questions = shuffleArray(lexicon).slice(0, numQuestions);
}

// Hide all screens
function hideAllScreens() {
  document.getElementById('start-screen-container').style.display = 'none';
  document.getElementById('settings-screen-container').style.display = 'none';
  document.getElementById('quiz-screen-container').style.display = 'none';
  document.getElementById('results-screen-container').style.display = 'none';
  document.getElementById('about-screen-container').style.display = 'none';
  document.getElementById('review-screen-container').style.display = 'none';
  document.getElementById('score-submission-screen').style.display = 'none';
  document.getElementById('leaderboard-screen-container').style.display = 'none';
  document.getElementById('lexicon-screen-container').style.display = 'none';
}

function loadBGM() {
  bgmContext = new (window.AudioContext || window.webkitAudioContext)();
  fetch('bgm.mp3')
    .then(response => response.arrayBuffer())
    .then(data => bgmContext.decodeAudioData(data))
    .then(buffer => {
      bgmBuffer = buffer;
    });
}

function playBGM() {
  if (bgmEnabled && bgmBuffer) {
    bgmSource = bgmContext.createBufferSource();
    bgmSource.buffer = bgmBuffer;
    bgmSource.connect(bgmContext.destination);
    bgmSource.loop = true;
    bgmSource.start(0);
  }
}

function stopBGM() {
  if (bgmSource) {
    bgmSource.stop();
    bgmSource.disconnect();
  }
}