-- 010: tighter food groups after real searches.
--  - "مشاوي" = kebab-type grills only: no "grill" tag (the AI put it on flame-grilled burgers).
--  - "لحم" no longer matches "ستيكرات" (word "ستيك" dropped; "steak" stays), and no "grill" tag.
--  - Offers already in the list get the new "meat" tag: beef burgers and grills with no chicken in them.
update food_groups set tags = '{meat}',
  terms = '{لحم,لحوم,لحمه,ستيك لحم,steak,beef,lamb,كباب,كفته,حنيذ,مظبي,مفطح,مشاوي,مشويات,برجر لحم,بخاري}'
  where word in ('لحم','لحوم','لحمه','meat','beef');
update food_groups set tags = '{}',
  terms = '{مشاوي,مشويات,مشوي,كباب,شيش,كفته,اوصال,تكه,فحم,شوايه}'
  where word in ('مشاوي','مشويات');

update offers set food_tags = array_append(food_tags, 'meat')
where not ('meat' = any(food_tags))
  and (food_tags && '{burger,grill}')
  and search_text !~ '(دجاج|فراخ|chicken|سمك|روبيان|قهوه|coffee)';
