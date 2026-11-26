# Speech accuracy eval

Engines: `sarvam_names` is Sarvam Saaras v4 given this user's payee names as keyterms (what the app does); `sarvam_plain` is the same audio with no names.

Read with care: the audio is synthetic (Microsoft's Indian neural voices), not real users, and the parser fixes made on 27 Nov (numbers glued to words, the Hindi full stop, 'wale' forms, a final 'do' meaning 'give') came from misses in this same set. Real-mic testing is still the final check.

Chrome's own recogniser is not scored here: fed these files as a fake microphone it detected speech but returned no text, so the run was dropped. Chrome also rejects payee-name hints for online recognition (`phrases-not-supported`), so without Sarvam the names cannot be passed to it. In the real-mic test on 27 Nov, Chrome turned "A Sharma General Store 250" into usable text but heard a payee request as "When someone's treating you".

44 phrases (English, Hindi, Hinglish, and 4 names that are not saved payees), 2 Indian neural voices per language, clean and with pink noise (about 10 dB SNR).
Right = Bol Pay held the right payee and amount (or asked which of the two Sharma stores). Asked = it asked again. Wrong = it would have shown the confirm screen for the wrong payee or amount.

| Engine | Audio | Clips | Right | Asked again | Wrong | Service failed |
|---|---|---|---|---|---|---|
| sarvam_names | clean | 88 | 84 (95%) | 3 (3%) | 1 (1%) | 0 |
| sarvam_names | noisy | 88 | 86 (98%) | 1 (1%) | 1 (1%) | 0 |
| sarvam_names | all | 176 | 170 (97%) | 4 (2%) | 2 (1%) | 0 |
| sarvam_plain | clean | 88 | 81 (92%) | 6 (7%) | 1 (1%) | 0 |
| sarvam_plain | noisy | 88 | 83 (94%) | 4 (5%) | 1 (1%) | 0 |
| sarvam_plain | all | 176 | 164 (93%) | 10 (6%) | 2 (1%) | 0 |

## Every clip that was not right

| Engine | Clip | Result | Said | Heard |
|---|---|---|---|---|
| sarvam_names | 05-0-clean | asked | Pay Maa 2000 | Pema 2000. |
| sarvam_names | 05-0-noisy | asked | Pay Maa 2000 | Pema 2000. |
| sarvam_names | 13-0-clean | asked | Pay the fruit wala 80 | Pay the fruit वाला, AT. |
| sarvam_names | 13-0-noisy | wrong | Pay the fruit wala 80 | Pay the Fruit Wala eighteen. |
| sarvam_names | 13-1-clean | asked | Pay the fruit wala 80 | Pay the fruit वाला UPI. |
| sarvam_names | 38-0-clean | wrong | Apollo Pharmacy को 250 रुपये pay करो | Apollo Pharmacy को ₹2500 pay करो। |
| sarvam_plain | 05-0-clean | asked | Pay Maa 2000 | Pema 2000 |
| sarvam_plain | 05-0-noisy | asked | Pay Maa 2000 | Pema 2000. |
| sarvam_plain | 05-1-noisy | asked | Pay Maa 2000 | Payma 2000. |
| sarvam_plain | 06-1-clean | asked | Pay Sharma General Store in Saket 180 | Pay Sharma General Store InSAKET 180 |
| sarvam_plain | 12-1-clean | asked | Pay Anil bhai 300 | Pay અનિલભાઈ 300. |
| sarvam_plain | 13-0-clean | asked | Pay the fruit wala 80 | Pay The Fruit WalaAT |
| sarvam_plain | 13-0-noisy | wrong | Pay the fruit wala 80 | Pay The FRUIT Wala18 |
| sarvam_plain | 13-1-clean | asked | Pay the fruit wala 80 | Pay The Fruit WalaAT |
| sarvam_plain | 13-1-noisy | asked | Pay the fruit wala 80 | Pay The Fruit WalaAT |
| sarvam_plain | 18-1-clean | asked | Pay Salim bhai 60 | Pay સલીન ભાઈ 60. |
| sarvam_plain | 18-1-noisy | asked | Pay Salim bhai 60 | Pay સલીનભાઈ 60. |
| sarvam_plain | 38-0-clean | wrong | Apollo Pharmacy को 250 रुपये pay करो | Apollo Pharmacy को ₹2500 pay करो। |
