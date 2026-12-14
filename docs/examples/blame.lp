% Ann and Bob both want room 1, and a room holds one guest.
want(ann,1). want(bob,1).
stay(G,R) :- want(G,R).
:- stay(G1,R), stay(G2,R), G1 < G2.
% @expect sat
