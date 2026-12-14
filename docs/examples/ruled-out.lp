% Room 1 is closed, so Ann cannot stay in it.
room(1). closed(1).
{ stay(ann,R) : room(R) }.
:- stay(ann,R), closed(R).
#show stay/2.
% @expect sat
% @brave { stay(ann,1) }
