% Orders are packed once paid, labelled once packed, and shipped once packed and labelled.
% The labelling rule was loosened to label rush orders straight away, so the unpaid o2 should not ship.
order(o1;o2). paid(o1). rush(o2).
packed(O) :- order(O), paid(O).
labelled(O) :- packed(O).
labelled(O) :- order(O), rush(O).
shipped(O) :- packed(O), labelled(O).
shipped(O) :- labelled(O), rush(O).
#show order/1. #show shipped/1.
% @expect sat
% @query no { shipped(o2) }
