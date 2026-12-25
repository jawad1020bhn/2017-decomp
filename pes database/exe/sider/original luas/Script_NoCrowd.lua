--- This script was specially made for SiderX - © Copyright 2025 
local fileroot = ".\\content\\SiderX_NoCrowd"
local tid

function set_tournament_id(ctx, tournament_id)
    tid = tournament_id or nil
    return tournament_id
end

local function fixdemo(ctx, options)
  stadium_id = ctx.stadium
  home_id = ctx.home_team
  
        if stadium_id == 1 then
              Data = "1"
        elseif stadium_id == 2 then
              Data = "2"
        elseif stadium_id == 3 then
              Data = "3"
        elseif stadium_id == 4 then
              Data = "4"
        elseif stadium_id == 5 then
              Data = "5"
        elseif stadium_id == 6 then
              Data = "6"
        elseif stadium_id == 7 then
              Data = "7"
        elseif stadium_id == 8 then
              Data = "8"
        elseif stadium_id == 9 then
              Data = "9"
        elseif stadium_id == 10 then
              Data = "10"
        elseif stadium_id == 11 then
              Data = "11"
        elseif stadium_id == 12 then
              Data = "12"
        elseif stadium_id == 13 then
              Data = "13"
        elseif stadium_id == 14 then
              Data = "14"
        elseif stadium_id == 15 then
              Data = "15"
        elseif stadium_id == 16 then
              Data = "16"
        elseif stadium_id == 17 then
              Data = "17"
        elseif stadium_id == 18 then
              Data = "18"
        elseif stadium_id == 19 then
              Data = "19"
        elseif stadium_id == 20 then
              Data = "20"
        elseif stadium_id == 21 then
              Data = "21"
        elseif stadium_id == 22 then
              Data = "22"
        elseif stadium_id == 23 then
              Data = "23"
        elseif stadium_id == 24 then
              Data = "24"
        elseif stadium_id == 25 then
              Data = "25"
        elseif stadium_id == 26 then
              Data = "26"
        elseif stadium_id == 27 then
              Data = "27"
        elseif stadium_id == 28 then
              Data = "28"
        elseif stadium_id == 29 then
              Data = "29"
        elseif stadium_id == 30 then
              Data = "30"
        elseif stadium_id == 31 then
              Data = "31"
        elseif stadium_id == 32 then
              Data = "32"
        elseif stadium_id == 33 then
              Data = "33"
        elseif stadium_id == 34 then
              Data = "34"
        elseif stadium_id == 35 then
              Data = "35"
        elseif stadium_id == 36 then
              Data = "36"
        elseif stadium_id == 37 then
              Data = "37"
        elseif stadium_id == 38 then
              Data = "38"
        elseif stadium_id == 39 then
              Data = "39"
        elseif stadium_id == 40 then
              Data = "40"
        elseif stadium_id == 41 then
              Data = "41"
        elseif stadium_id == 42 then
              Data = "42"
        elseif stadium_id == 43 then
              Data = "43"
        elseif stadium_id == 44 then
              Data = "44"
        elseif stadium_id == 45 then
              Data = "45"
        elseif stadium_id == 46 then
              Data = "46"
        elseif stadium_id == 47 then
              Data = "47"
        elseif stadium_id == 48 then
              Data = "48"
        elseif stadium_id == 49 then
              Data = "49"
        elseif stadium_id == 50 then
              Data = "50"
        elseif stadium_id == 51 then
              Data = "51"
        elseif stadium_id == 52 then
              Data = "52"
        elseif stadium_id == 53 then
              Data = "53"
        elseif stadium_id == 54 then
              Data = "54"
        elseif stadium_id == 55 then
              Data = "55"
        elseif stadium_id == 56 then
              Data = "56"
        elseif stadium_id == 57 then
              Data = "57"
        elseif stadium_id == 58 then
              Data = "58"
        elseif stadium_id == 59 then
              Data = "59"
        elseif stadium_id == 60 then
              Data = "60"
        elseif stadium_id == 61 then
              Data = "61"
        elseif stadium_id == 62 then
              Data = "62"
        elseif stadium_id == 63 then
              Data = "63"
        elseif stadium_id == 64 then
              Data = "64"
        elseif stadium_id == 65 then
              Data = "65"
        elseif stadium_id == 66 then
              Data = "66"
        elseif stadium_id == 67 then
              Data = "67"
        elseif stadium_id == 68 then
              Data = "68"
        elseif stadium_id == 69 then
              Data = "69"
        elseif stadium_id == 70 then
              Data = "70"
        elseif stadium_id == 71 then
              Data = "71"
        elseif stadium_id == 72 then
              Data = "72"
        elseif stadium_id == 73 then
              Data = "73"
        elseif stadium_id == 74 then
              Data = "74"
        elseif stadium_id == 75 then
              Data = "75"
        elseif stadium_id == 76 then
              Data = "76"
        elseif stadium_id == 77 then
              Data = "77"
        elseif stadium_id == 78 then
              Data = "78"
        elseif stadium_id == 79 then
              Data = "79"
        elseif stadium_id == 80 then
              Data = "80"
        elseif stadium_id == 81 then
              Data = "81"
        elseif stadium_id == 82 then
              Data = "82"
        elseif stadium_id == 83 then
              Data = "83"
        elseif stadium_id == 84 then
              Data = "84"
        elseif stadium_id == 85 then
              Data = "85"
        elseif stadium_id == 86 then
              Data = "86"
        elseif stadium_id == 87 then
              Data = "87"
        elseif stadium_id == 88 then
              Data = "88"
        elseif stadium_id == 89 then
              Data = "89"
        elseif stadium_id == 90 then
              Data = "90"
        elseif stadium_id == 91 then
              Data = "91"
        elseif stadium_id == 92 then
              Data = "92"
        elseif stadium_id == 93 then
              Data = "93"
        elseif stadium_id == 94 then
              Data = "94"
        elseif stadium_id == 95 then
              Data = "95"
        elseif stadium_id == 96 then
              Data = "96"
        elseif stadium_id == 97 then
              Data = "97"
        elseif stadium_id == 98 then
              Data = "98"
        elseif stadium_id == 99 then
              Data = "99"
        elseif stadium_id == 100 then
              Data = "100"
        elseif stadium_id == 101 then
              Data = "101"
        elseif stadium_id == 102 then
              Data = "102"
        elseif stadium_id == 103 then
              Data = "103"
        elseif stadium_id == 104 then
              Data = "104"
        elseif stadium_id == 105 then
              Data = "105"
        elseif stadium_id == 106 then
              Data = "106"
        elseif stadium_id == 107 then
              Data = "107"
        elseif stadium_id == 108 then
              Data = "108"
        elseif stadium_id == 109 then
              Data = "109"
        elseif stadium_id == 110 then
              Data = "110"
        elseif stadium_id == 111 then
              Data = "111"
        elseif stadium_id == 112 then
              Data = "112"
        elseif stadium_id == 113 then
              Data = "113"
        elseif stadium_id == 114 then
              Data = "114"
        elseif stadium_id == 115 then
              Data = "115"
        elseif stadium_id == 116 then
              Data = "116"
        elseif stadium_id == 117 then
              Data = "117"
        elseif stadium_id == 118 then
              Data = "118"
        elseif stadium_id == 119 then
              Data = "119"
        elseif stadium_id == 120 then
              Data = "120"
        elseif stadium_id == 121 then
              Data = "121"
        elseif stadium_id == 122 then
              Data = "122"
        elseif stadium_id == 123 then
              Data = "123"
        elseif stadium_id == 124 then
              Data = "124"
        elseif stadium_id == 125 then
              Data = "125"
        elseif stadium_id == 126 then
              Data = "126"
        elseif stadium_id == 127 then
              Data = "127"
        elseif stadium_id == 128 then
              Data = "128"
        elseif stadium_id == 129 then
              Data = "129"
        elseif stadium_id == 130 then
              Data = "130"
        elseif stadium_id == 131 then
              Data = "131"
        elseif stadium_id == 132 then
              Data = "132"
        elseif stadium_id == 133 then
              Data = "133"
        elseif stadium_id == 134 then
              Data = "134"
        elseif stadium_id == 135 then
              Data = "135"
        elseif stadium_id == 136 then
              Data = "136"
        elseif stadium_id == 137 then
              Data = "137"
        elseif stadium_id == 138 then
              Data = "138"
        elseif stadium_id == 139 then
              Data = "139"
        elseif stadium_id == 140 then
              Data = "140"
        elseif stadium_id == 141 then
              Data = "141"
        elseif stadium_id == 142 then
              Data = "142"
        elseif stadium_id == 143 then
              Data = "143"
        elseif stadium_id == 144 then
              Data = "144"
        elseif stadium_id == 145 then
              Data = "145"
        elseif stadium_id == 146 then
              Data = "146"
        elseif stadium_id == 147 then
              Data = "147"
        elseif stadium_id == 148 then
              Data = "148"
        elseif stadium_id == 149 then
              Data = "149"
        elseif stadium_id == 150 then
              Data = "150"
        elseif stadium_id == 151 then
              Data = "151"
        elseif stadium_id == 152 then
              Data = "152"
        elseif stadium_id == 153 then
              Data = "153"
        elseif stadium_id == 154 then
              Data = "154"
        elseif stadium_id == 155 then
              Data = "155"
        elseif stadium_id == 156 then
              Data = "156"
        elseif stadium_id == 157 then
              Data = "157"
        elseif stadium_id == 158 then
              Data = "158"
        elseif stadium_id == 159 then
              Data = "159"
        elseif stadium_id == 160 then
              Data = "160"
        elseif stadium_id == 161 then
              Data = "161"
        elseif stadium_id == 162 then
              Data = "162"
        elseif stadium_id == 163 then
              Data = "163"
        elseif stadium_id == 164 then
              Data = "164"
        elseif stadium_id == 165 then
              Data = "165"
        elseif stadium_id == 166 then
              Data = "166"
        elseif stadium_id == 167 then
              Data = "167"
        elseif stadium_id == 168 then
              Data = "168"
        elseif stadium_id == 169 then
              Data = "169"
        elseif stadium_id == 170 then
              Data = "170"
        elseif stadium_id == 171 then
              Data = "171"
        elseif stadium_id == 172 then
              Data = "172"
        elseif stadium_id == 173 then
              Data = "173"
        elseif stadium_id == 174 then
              Data = "174"
        elseif stadium_id == 175 then
              Data = "175"
        elseif stadium_id == 176 then
              Data = "176"
        elseif stadium_id == 177 then
              Data = "177"
        elseif stadium_id == 178 then
              Data = "178"
        elseif stadium_id == 179 then
              Data = "179"
        elseif stadium_id == 180 then
              Data = "180"
        elseif stadium_id == 181 then
              Data = "181"
        elseif stadium_id == 182 then
              Data = "182"
        elseif stadium_id == 183 then
              Data = "183"
        elseif stadium_id == 184 then
              Data = "184"
        elseif stadium_id == 185 then
              Data = "185"
        elseif stadium_id == 186 then
              Data = "186"
        elseif stadium_id == 187 then
              Data = "187"
        elseif stadium_id == 188 then
              Data = "188"
        elseif stadium_id == 189 then
              Data = "189"
        elseif stadium_id == 190 then
              Data = "190"
        elseif stadium_id == 191 then
              Data = "191"
        elseif stadium_id == 192 then
              Data = "192"
        elseif stadium_id == 193 then
              Data = "193"
        elseif stadium_id == 194 then
              Data = "194"
        elseif stadium_id == 195 then
              Data = "195"
        elseif stadium_id == 196 then
              Data = "196"
        elseif stadium_id == 197 then
              Data = "197"
        elseif stadium_id == 198 then
              Data = "198"
        elseif stadium_id == 199 then
              Data = "199"
        elseif stadium_id == 200 then
              Data = "200"
        elseif stadium_id == 201 then
              Data = "201"
        elseif stadium_id == 202 then
              Data = "202"
        elseif stadium_id == 203 then
              Data = "203"
        elseif stadium_id == 204 then
              Data = "204"
        elseif stadium_id == 205 then
              Data = "205"
        elseif stadium_id == 206 then
              Data = "206"
        elseif stadium_id == 207 then
              Data = "207"
        elseif stadium_id == 208 then
              Data = "208"
        elseif stadium_id == 209 then
              Data = "209"
        elseif stadium_id == 210 then
              Data = "210"
        elseif stadium_id == 211 then
              Data = "211"
        elseif stadium_id == 212 then
              Data = "212"
        elseif stadium_id == 213 then
              Data = "213"
        elseif stadium_id == 214 then
              Data = "214"
        elseif stadium_id == 215 then
              Data = "215"
        elseif stadium_id == 216 then
              Data = "216"
        elseif stadium_id == 217 then
              Data = "217"
        elseif stadium_id == 218 then
              Data = "218"
        elseif stadium_id == 219 then
              Data = "219"
        elseif stadium_id == 220 then
              Data = "220"
        elseif stadium_id == 221 then
              Data = "221"
        elseif stadium_id == 222 then
              Data = "222"
        elseif stadium_id == 223 then
              Data = "223"
        elseif stadium_id == 224 then
              Data = "224"
        elseif stadium_id == 225 then
              Data = "225"
        elseif stadium_id == 226 then
              Data = "226"
        elseif stadium_id == 227 then
              Data = "227"
        elseif stadium_id == 228 then
              Data = "228"
        elseif stadium_id == 229 then
              Data = "229"
        elseif stadium_id == 230 then
              Data = "230"
        elseif stadium_id == 231 then
              Data = "231"
        elseif stadium_id == 232 then
              Data = "232"
        elseif stadium_id == 233 then
              Data = "233"
        elseif stadium_id == 234 then
              Data = "234"
        elseif stadium_id == 235 then
              Data = "235"
        elseif stadium_id == 236 then
              Data = "236"
        elseif stadium_id == 237 then
              Data = "237"
        elseif stadium_id == 238 then
              Data = "238"
        elseif stadium_id == 239 then
              Data = "239"
        elseif stadium_id == 240 then
              Data = "240"
        elseif stadium_id == 241 then
              Data = "241"
        elseif stadium_id == 242 then
              Data = "242"
        elseif stadium_id == 243 then
              Data = "243"
        elseif stadium_id == 244 then
              Data = "244"
        elseif stadium_id == 245 then
              Data = "245"
        elseif stadium_id == 246 then
              Data = "246"
        elseif stadium_id == 247 then
              Data = "247"
        elseif stadium_id == 248 then
              Data = "248"
        elseif stadium_id == 249 then
              Data = "249"
        elseif stadium_id == 250 then
              Data = "250"
        elseif stadium_id == 251 then
              Data = "251"
        elseif stadium_id == 252 then
              Data = "252"
        elseif stadium_id == 253 then
              Data = "253"
        elseif stadium_id == 254 then
              Data = "254"
        elseif stadium_id == 255 then
              Data = "255"
        elseif stadium_id == 256 then
              Data = "256"
        elseif stadium_id == 257 then
              Data = "257"
        elseif stadium_id == 258 then
              Data = "258"
        elseif stadium_id == 259 then
              Data = "259"
        elseif stadium_id == 260 then
              Data = "260"
        elseif stadium_id == 261 then
              Data = "261"
        elseif stadium_id == 262 then
              Data = "262"
        elseif stadium_id == 263 then
              Data = "263"
        elseif stadium_id == 264 then
              Data = "264"
        elseif stadium_id == 265 then
              Data = "265"
        elseif stadium_id == 266 then
              Data = "266"
        elseif stadium_id == 267 then
              Data = "267"
        elseif stadium_id == 268 then
              Data = "268"
        elseif stadium_id == 269 then
              Data = "269"
        elseif stadium_id == 270 then
              Data = "270"
        elseif stadium_id == 271 then
              Data = "271"
        elseif stadium_id == 272 then
              Data = "272"
        elseif stadium_id == 273 then
              Data = "273"
        elseif stadium_id == 274 then
              Data = "274"
        elseif stadium_id == 275 then
              Data = "275"
        elseif stadium_id == 276 then
              Data = "276"
        elseif stadium_id == 277 then
              Data = "277"
        elseif stadium_id == 278 then
              Data = "278"
        elseif stadium_id == 279 then
              Data = "279"
        elseif stadium_id == 280 then
              Data = "280"
        elseif stadium_id == 281 then
              Data = "281"
        elseif stadium_id == 282 then
              Data = "282"
        elseif stadium_id == 283 then
              Data = "283"
        elseif stadium_id == 284 then
              Data = "284"
        elseif stadium_id == 285 then
              Data = "285"
        elseif stadium_id == 286 then
              Data = "286"
        elseif stadium_id == 287 then
              Data = "287"
        elseif stadium_id == 288 then
              Data = "288"
        elseif stadium_id == 289 then
              Data = "289"
        elseif stadium_id == 290 then
              Data = "290"
        elseif stadium_id == 291 then
              Data = "291"
        elseif stadium_id == 292 then
              Data = "292"
        elseif stadium_id == 293 then
              Data = "293"
        elseif stadium_id == 294 then
              Data = "294"
        elseif stadium_id == 295 then
              Data = "295"
        elseif stadium_id == 296 then
              Data = "296"
        elseif stadium_id == 297 then
              Data = "297"
        elseif stadium_id == 298 then
              Data = "298"
        elseif stadium_id == 299 then
              Data = "299"
        elseif stadium_id == 300 then
              Data = "300"
        elseif stadium_id == 301 then
              Data = "301"
        elseif stadium_id == 302 then
              Data = "302"
        elseif stadium_id == 303 then
              Data = "303"
        elseif stadium_id == 304 then
              Data = "304"
        elseif stadium_id == 305 then
              Data = "305"
        elseif stadium_id == 306 then
              Data = "306"
        elseif stadium_id == 307 then
              Data = "307"
        elseif stadium_id == 308 then
              Data = "308"
        elseif stadium_id == 309 then
              Data = "309"
        elseif stadium_id == 310 then
              Data = "310"
        elseif stadium_id == 311 then
              Data = "311"
        elseif stadium_id == 312 then
              Data = "312"
        elseif stadium_id == 313 then
              Data = "313"
        elseif stadium_id == 314 then
              Data = "314"
        elseif stadium_id == 315 then
              Data = "315"
        elseif stadium_id == 316 then
              Data = "316"
        elseif stadium_id == 317 then
              Data = "317"
        elseif stadium_id == 318 then
              Data = "318"
        elseif stadium_id == 319 then
              Data = "319"
        elseif stadium_id == 320 then
              Data = "320"
        elseif stadium_id == 321 then
              Data = "321"
        elseif stadium_id == 322 then
              Data = "322"
        elseif stadium_id == 323 then
              Data = "323"
        elseif stadium_id == 324 then
              Data = "324"
        elseif stadium_id == 325 then
              Data = "325"
        elseif stadium_id == 326 then
              Data = "326"
        elseif stadium_id == 327 then
              Data = "327"
        elseif stadium_id == 328 then
              Data = "328"
        elseif stadium_id == 329 then
              Data = "329"
        elseif stadium_id == 330 then
              Data = "330"
        elseif stadium_id == 331 then
              Data = "331"
        elseif stadium_id == 332 then
              Data = "332"
        elseif stadium_id == 333 then
              Data = "333"
        elseif stadium_id == 334 then
              Data = "334"
        elseif stadium_id == 335 then
              Data = "335"
        elseif stadium_id == 336 then
              Data = "336"
        elseif stadium_id == 337 then
              Data = "337"
        elseif stadium_id == 338 then
              Data = "338"
        elseif stadium_id == 339 then
              Data = "339"
        elseif stadium_id == 340 then
              Data = "340"
        elseif stadium_id == 341 then
              Data = "341"
        elseif stadium_id == 342 then
              Data = "342"
        elseif stadium_id == 343 then
              Data = "343"
        elseif stadium_id == 344 then
              Data = "344"
        elseif stadium_id == 345 then
              Data = "345"
        elseif stadium_id == 346 then
              Data = "346"
        elseif stadium_id == 347 then
              Data = "347"
        elseif stadium_id == 348 then
              Data = "348"
        elseif stadium_id == 349 then
              Data = "349"
        elseif stadium_id == 350 then
              Data = "350"
        elseif stadium_id == 351 then
              Data = "351"
        elseif stadium_id == 352 then
              Data = "352"
        elseif stadium_id == 353 then
              Data = "353"
        elseif stadium_id == 354 then
              Data = "354"
        elseif stadium_id == 355 then
              Data = "355"
        elseif stadium_id == 356 then
              Data = "356"
        elseif stadium_id == 357 then
              Data = "357"
        elseif stadium_id == 358 then
              Data = "358"
        elseif stadium_id == 359 then
              Data = "359"
        elseif stadium_id == 360 then
              Data = "360"
        elseif stadium_id == 361 then
              Data = "361"
        elseif stadium_id == 362 then
              Data = "362"
        elseif stadium_id == 363 then
              Data = "363"
        elseif stadium_id == 364 then
              Data = "364"
        elseif stadium_id == 365 then
              Data = "365"
        elseif stadium_id == 366 then
              Data = "366"
        elseif stadium_id == 367 then
              Data = "367"
        elseif stadium_id == 368 then
              Data = "368"
        elseif stadium_id == 369 then
              Data = "369"
        elseif stadium_id == 370 then
              Data = "370"
        elseif stadium_id == 371 then
              Data = "371"
        elseif stadium_id == 372 then
              Data = "372"
        elseif stadium_id == 373 then
              Data = "373"
        elseif stadium_id == 374 then
              Data = "374"
        elseif stadium_id == 375 then
              Data = "375"
        elseif stadium_id == 376 then
              Data = "376"
        elseif stadium_id == 377 then
              Data = "377"
        elseif stadium_id == 378 then
              Data = "378"
        elseif stadium_id == 379 then
              Data = "379"
        elseif stadium_id == 380 then
              Data = "380"
        elseif stadium_id == 381 then
              Data = "381"
        elseif stadium_id == 382 then
              Data = "382"
        elseif stadium_id == 383 then
              Data = "383"
        elseif stadium_id == 384 then
              Data = "384"
        elseif stadium_id == 385 then
              Data = "385"
        elseif stadium_id == 386 then
              Data = "386"
        elseif stadium_id == 387 then
              Data = "387"
        elseif stadium_id == 388 then
              Data = "388"
        elseif stadium_id == 389 then
              Data = "389"
        elseif stadium_id == 390 then
              Data = "390"
        elseif stadium_id == 391 then
              Data = "391"
        elseif stadium_id == 392 then
              Data = "392"
        elseif stadium_id == 393 then
              Data = "393"
        elseif stadium_id == 394 then
              Data = "394"
        elseif stadium_id == 395 then
              Data = "395"
        elseif stadium_id == 396 then
              Data = "396"
        elseif stadium_id == 397 then
              Data = "397"
        elseif stadium_id == 398 then
              Data = "398"
        elseif stadium_id == 399 then
              Data = "399"

else
     Data = nil
  end
end

local function make_key(ctx, filename)
	fixdemo(ctx)
    if tid and Data ~= nil then
       return string.format("%s:%s", Data, filename)
    end
  end

local function get_filepath(ctx, filename, key)
    if tid and Data ~= nil then
        return string.format("%s\\%s\\%s", fileroot, Data, filename)
    end
end

local function printlog(ctx)
    if Data ~= nil then
       log("fixdemo switching to: " .. Data)
	end
end

local function init(ctx)
    if fileroot:sub(1,1)=='.' then
        fileroot = ctx.sider_dir .. fileroot
    end
    ctx.register("set_tournament_id", set_tournament_id)
    ctx.register("livecpk_make_key", make_key)
    ctx.register("livecpk_get_filepath", get_filepath)
	 ctx.register("tournament_check_for_trophy", printlog)
end

return { init = init }